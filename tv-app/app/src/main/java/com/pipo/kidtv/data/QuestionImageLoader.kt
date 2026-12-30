package com.pipo.kidtv.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * Lightweight bitmap loader tailored for low-RAM Android TV boxes (FPT Play 650).
 * Layer 1: 4 MB in-memory LruCache (2-pass decoded, capped around 640x360 RGB_565).
 * Layer 2: 20 MB atomic LRU disk cache so question illustrations & avatars work offline.
 */
object QuestionImageLoader {
    private const val MAX_WIDTH = 640
    private const val MAX_HEIGHT = 360
    private const val CACHE_KB = 4 * 1024
    private const val DEFAULT_MAX_DISK_BYTES = 20L * 1024L * 1024L

    private val client = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .build()

    private val cache = object : LruCache<String, Bitmap>(CACHE_KB) {
        override fun sizeOf(key: String, value: Bitmap): Int = (value.byteCount / 1024).coerceAtLeast(1)
    }

    @Volatile
    private var diskDir: File? = null

    @Volatile
    private var maxDiskBytes: Long = DEFAULT_MAX_DISK_BYTES

    fun init(context: Context) {
        val dir = File(context.applicationContext.cacheDir, "pipo_img_cache")
        if (!dir.exists()) dir.mkdirs()
        diskDir = dir
        maxDiskBytes = DEFAULT_MAX_DISK_BYTES
    }

    internal fun initForTest(dir: File, maxBytes: Long = DEFAULT_MAX_DISK_BYTES) {
        if (!dir.exists()) dir.mkdirs()
        diskDir = dir
        maxDiskBytes = maxBytes
    }

    internal fun clearMemoryCacheForTest() {
        cache.evictAll()
    }

    internal fun cacheKeyFor(fullUrl: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(fullUrl.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) } + ".bin"
    }

    internal fun writeToDisk(fullUrl: String, bytes: ByteArray) {
        val dir = diskDir ?: return
        if (!dir.exists()) dir.mkdirs()
        val dest = File(dir, cacheKeyFor(fullUrl))
        val tmp = File(dir, "${dest.name}.tmp")
        tmp.writeBytes(bytes)
        if (!tmp.renameTo(dest)) {
            dest.writeBytes(bytes)
            tmp.delete()
        }
        dest.setLastModified(System.currentTimeMillis())
        trimDiskCache(dir, maxDiskBytes)
    }

    internal fun readFromDisk(fullUrl: String): ByteArray? {
        val dir = diskDir ?: return null
        val file = File(dir, cacheKeyFor(fullUrl))
        if (!file.isFile || file.length() <= 0L) return null
        return runCatching {
            file.setLastModified(System.currentTimeMillis())
            file.readBytes()
        }.getOrNull()
    }

    internal fun trimDiskCache(dir: File, maxBytes: Long) {
        val files = dir.listFiles { f -> f.isFile && f.name.endsWith(".bin") } ?: return
        var total = files.sumOf { it.length() }
        if (total <= maxBytes) return
        files.sortedBy { it.lastModified() }.forEach { f ->
            if (total <= maxBytes) return@forEach
            val len = f.length()
            if (f.delete()) {
                total -= len
            }
        }
    }

    private fun resolveUrl(serverBaseUrl: String, imageUrl: String?): String? {
        if (imageUrl.isNullOrBlank()) return null
        return when {
            imageUrl.startsWith("http://") || imageUrl.startsWith("https://") -> imageUrl
            serverBaseUrl.isBlank() -> null
            else -> "${serverBaseUrl.trimEnd('/')}/${imageUrl.trimStart('/')}"
        }
    }

    /** The device token must only go to the paired server, never to an external image host. */
    internal fun isOwnServer(serverBaseUrl: String, url: String): Boolean {
        val own = serverBaseUrl.toHttpUrlOrNull() ?: return false
        val target = url.toHttpUrlOrNull() ?: return false
        return own.scheme == target.scheme && own.host == target.host && own.port == target.port
    }

    private fun decodeBytes(bytes: ByteArray): Bitmap? {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (bounds.outWidth / sample > MAX_WIDTH * 2 || bounds.outHeight / sample > MAX_HEIGHT * 2) {
            sample *= 2
        }
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample
            inPreferredConfig = Bitmap.Config.RGB_565
        }
        return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
    }

    suspend fun load(serverBaseUrl: String, imageUrl: String?, tvToken: String = ""): Bitmap? {
        val fullUrl = resolveUrl(serverBaseUrl, imageUrl) ?: return null
        cache.get(fullUrl)?.let { if (!it.isRecycled) return it }

        return withContext(Dispatchers.IO) {
            // Layer 2: Disk cache (offline-safe)
            readFromDisk(fullUrl)?.let { cachedBytes ->
                val decoded = runCatching { decodeBytes(cachedBytes) }.getOrNull()
                if (decoded != null) {
                    cache.put(fullUrl, decoded)
                    return@withContext decoded
                }
            }

            // Layer 3: Network fetch + atomic disk store
            runCatching {
                val reqBuilder = Request.Builder().url(fullUrl).get()
                if (tvToken.isNotBlank() && isOwnServer(serverBaseUrl, fullUrl)) {
                    reqBuilder.header("X-TV-Token", tvToken)
                }
                client.newCall(reqBuilder.build()).execute().use { resp ->
                    if (!resp.isSuccessful) return@withContext null
                    val bytes = resp.body?.bytes() ?: return@withContext null
                    writeToDisk(fullUrl, bytes)
                    val decoded = decodeBytes(bytes) ?: return@withContext null
                    cache.put(fullUrl, decoded)
                    decoded
                }
            }.getOrNull()
        }
    }

    /**
     * Download missing images straight into the disk cache in background after bootstrap.
     */
    suspend fun prefetch(serverBaseUrl: String, urls: Collection<String?>, tvToken: String = "") {
        val dir = diskDir ?: return
        val distinct = urls.mapNotNull { resolveUrl(serverBaseUrl, it) }.distinct()
        if (distinct.isEmpty()) return
        withContext(Dispatchers.IO) {
            distinct.forEach { fullUrl ->
                val file = File(dir, cacheKeyFor(fullUrl))
                if (file.isFile && file.length() > 0L) return@forEach
                runCatching {
                    val reqBuilder = Request.Builder().url(fullUrl).get()
                    if (tvToken.isNotBlank() && isOwnServer(serverBaseUrl, fullUrl)) {
                        reqBuilder.header("X-TV-Token", tvToken)
                    }
                    client.newCall(reqBuilder.build()).execute().use { resp ->
                        if (!resp.isSuccessful) return@use
                        val bytes = resp.body?.bytes() ?: return@use
                        writeToDisk(fullUrl, bytes)
                    }
                }
            }
        }
    }
}
