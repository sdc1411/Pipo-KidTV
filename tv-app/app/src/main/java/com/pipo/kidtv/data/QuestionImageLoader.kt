package com.pipo.kidtv.data

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.LruCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

/**
 * Lightweight bitmap loader tailored for low-RAM Android TV boxes (FPT Play 650).
 * Uses a 4 MB LruCache and 2-pass decoding capped around 640x360 pixels.
 */
object QuestionImageLoader {
    private const val MAX_WIDTH = 640
    private const val MAX_HEIGHT = 360
    private const val CACHE_KB = 4 * 1024

    private val client = OkHttpClient.Builder()
        .connectTimeout(6, TimeUnit.SECONDS)
        .readTimeout(8, TimeUnit.SECONDS)
        .build()

    private val cache = object : LruCache<String, Bitmap>(CACHE_KB) {
        override fun sizeOf(key: String, value: Bitmap): Int = (value.byteCount / 1024).coerceAtLeast(1)
    }

    suspend fun load(serverBaseUrl: String, imageUrl: String?, tvToken: String = ""): Bitmap? {
        if (imageUrl.isNullOrBlank()) return null
        val fullUrl = when {
            imageUrl.startsWith("http://") || imageUrl.startsWith("https://") -> imageUrl
            serverBaseUrl.isBlank() -> return null
            else -> "${serverBaseUrl.trimEnd('/')}/${imageUrl.trimStart('/')}"
        }
        cache.get(fullUrl)?.let { if (!it.isRecycled) return it }

        return withContext(Dispatchers.IO) {
            runCatching {
                val reqBuilder = Request.Builder().url(fullUrl).get()
                if (tvToken.isNotBlank()) {
                    reqBuilder.header("X-TV-Token", tvToken)
                }
                client.newCall(reqBuilder.build()).execute().use { resp ->
                    if (!resp.isSuccessful) return@withContext null
                    val bytes = resp.body?.bytes() ?: return@withContext null
                    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return@withContext null

                    var sample = 1
                    while (bounds.outWidth / sample > MAX_WIDTH * 2 || bounds.outHeight / sample > MAX_HEIGHT * 2) {
                        sample *= 2
                    }
                    val opts = BitmapFactory.Options().apply {
                        inSampleSize = sample
                        inPreferredConfig = Bitmap.Config.RGB_565
                    }
                    val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
                        ?: return@withContext null
                    cache.put(fullUrl, decoded)
                    decoded
                }
            }.getOrNull()
        }
    }
}
