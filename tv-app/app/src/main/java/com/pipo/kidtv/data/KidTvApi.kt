package com.pipo.kidtv.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

class ApiHttpException(val code: Int, body: String) : IllegalStateException("HTTP $code: $body")
class PinLockedException(val retryAfterSec: Int, message: String) : IllegalStateException(message)

class KidTvApi(
    private val baseUrlProvider: () -> String,
    private val tokenProvider: () -> String
) {
    /** Called from a background thread when a heartbeat is refused because of its token. */
    @Volatile
    var onUnauthorized: (() -> Unit)? = null

    private val jsonMedia = "application/json; charset=utf-8".toMediaType()
    private val client = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .pingInterval(25, TimeUnit.SECONDS)
        .build()

    private fun reqBuilder(path: String): Request.Builder {
        val url = "${baseUrlProvider().trimEnd('/')}$path"
        return Request.Builder()
            .url(url)
            .header("X-TV-Token", tokenProvider())
    }

    suspend fun pairWithCode(serverUrl: String, code: String): JSONObject = withContext(Dispatchers.IO) {
        val cleanUrl = serverUrl.trim().trimEnd('/')
        val cleanCode = code.filter(Char::isDigit)
        val obj = JSONObject().put("code", cleanCode)
        val req = Request.Builder()
            .url("$cleanUrl/api/tv/pair")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                val detail = runCatching { JSONObject(body).optString("detail") }.getOrDefault("")
                throw IllegalStateException(detail.ifBlank { "Mã ghép nối không hợp lệ (${resp.code})" })
            }
            JSONObject(body)
        }
    }

    suspend fun fetchBootstrapRaw(): String = withContext(Dispatchers.IO) {
        val req = reqBuilder("/api/tv/bootstrap").get().build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
            body
        }
    }

    suspend fun verifyPin(pin: String, childId: String? = null): Boolean = withContext(Dispatchers.IO) {
        val obj = JSONObject().put("pin", pin)
        if (!childId.isNullOrBlank()) obj.put("child_id", childId)
        val req = reqBuilder("/api/tv/verify-pin")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (resp.code == 429) {
                val retryAfter = resp.header("Retry-After")?.toIntOrNull()?.coerceAtLeast(1) ?: 60
                val detail = runCatching { JSONObject(body).optString("detail") }
                    .getOrDefault("")
                    .ifBlank { "Nhập sai quá nhiều lần. Vui lòng thử lại sau ${retryAfter}s." }
                throw PinLockedException(retryAfter, detail)
            }
            if (!resp.isSuccessful) return@withContext false
            JSONObject(body).optBoolean("ok", false)
        }
    }

    suspend fun unlockDirect(childId: String): JSONObject = withContext(Dispatchers.IO) {
        val obj = JSONObject().put("child_id", childId)
        val req = reqBuilder("/api/tv/unlock-direct")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
            JSONObject(body)
        }
    }

    /** Throws unless the server confirmed the report, so the caller keeps it for a retry. */
    suspend fun reportUsage(reportId: String, childId: String, date: String, seconds: Int): JSONObject =
        withContext(Dispatchers.IO) {
            val obj = JSONObject()
                .put("report_id", reportId)
                .put("child_id", childId)
                .put("date", date)
                .put("seconds", seconds)
            val req = reqBuilder("/api/tv/usage")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
                JSONObject(body)
            }
        }

    suspend fun fetchOvertimeStatus(requestId: String): JSONObject = withContext(Dispatchers.IO) {
        val req = reqBuilder("/api/tv/overtime-request/$requestId").get().build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
            JSONObject(body)
        }
    }

    suspend fun startQuiz(
        childId: String,
        count: Int,
        excludeIds: List<String> = emptyList(),
        subjectId: String? = null
    ): List<QuizQuestion> = withContext(Dispatchers.IO) {
        val obj = JSONObject().put("child_id", childId).put("count", count)
        if (!subjectId.isNullOrBlank()) {
            obj.put("subject_id", subjectId)
        }
        if (excludeIds.isNotEmpty()) {
            val exArr = JSONArray()
            excludeIds.forEach { if (it.isNotBlank()) exArr.put(it) }
            obj.put("exclude_ids", exArr)
        }
        val req = reqBuilder("/api/tv/quiz/start")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw IllegalStateException("HTTP ${resp.code}")
            val arr = JSONObject(body).optJSONArray("questions") ?: JSONArray()
            JsonParsers.parseQuestionList(arr)
        }
    }

    suspend fun completeQuiz(
        childId: String,
        results: List<QuizResultItem>,
        earnBonus: Boolean = false,
        grantSession: Boolean = true,
        baseGoal: Int? = null,
        submissionId: String? = null
    ): JSONObject =
        withContext(Dispatchers.IO) {
            val arr = JSONArray()
            results.forEach {
                arr.put(
                    JSONObject()
                        .put("question_id", it.questionId)
                        .put("subject_id", it.subjectId)
                        .put("topic", it.topic)
                        .put("is_correct", it.isCorrect)
                        .put("is_makeup", it.isMakeup)
                )
            }
            val obj = JSONObject()
                .put("child_id", childId)
                .put("results", arr)
                .put("grant_session", grantSession)
                .put("earn_bonus", earnBonus)
            if (baseGoal != null && baseGoal > 0) {
                obj.put("base_goal", baseGoal)
            }
            if (!submissionId.isNullOrBlank()) {
                obj.put("submission_id", submissionId)
            }
            val req = reqBuilder("/api/tv/quiz/complete")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
                JSONObject(body)
            }
        }

    suspend fun fetchRewards(childId: String): Pair<List<RewardItem>, List<RewardRedemption>> =
        withContext(Dispatchers.IO) {
            val req = reqBuilder("/api/tv/rewards?child_id=$childId").get().build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
                val obj = JSONObject(body)
                val items = JsonParsers.parseRewardList(obj.optJSONArray("items") ?: JSONArray())
                val reds = JsonParsers.parseRedemptionList(obj.optJSONArray("redemptions") ?: JSONArray())
                items to reds
            }
        }

    suspend fun redeemReward(childId: String, rewardId: String): JSONObject =
        withContext(Dispatchers.IO) {
            val obj = JSONObject()
                .put("child_id", childId)
                .put("reward_id", rewardId)
            val req = reqBuilder("/api/tv/rewards/redeem")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val detail = runCatching { JSONObject(body).optString("detail") }.getOrDefault("")
                    throw IllegalStateException(detail.ifBlank { "HTTP ${resp.code}" })
                }
                JSONObject(body)
            }
        }

    suspend fun redeemStars(childId: String): JSONObject =
        withContext(Dispatchers.IO) {
            val obj = JSONObject().put("child_id", childId)
            val req = reqBuilder("/api/tv/redeem-stars")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val detail = runCatching { JSONObject(body).optString("detail") }.getOrDefault("")
                    throw IllegalStateException(detail.ifBlank { "HTTP ${resp.code}" })
                }
                JSONObject(body)
            }
        }

    suspend fun fetchAppVersion(): AppUpdateInfo = withContext(Dispatchers.IO) {
        val req = reqBuilder("/api/tv/app-version").get().build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw ApiHttpException(resp.code, body)
            JsonParsers.parseAppVersion(body)
        }
    }

    suspend fun downloadApk(
        downloadUrl: String,
        destFile: File,
        expectedSha256: String = "",
        onProgress: (Int) -> Unit = {}
    ): File = withContext(Dispatchers.IO) {
        destFile.parentFile?.mkdirs()
        val tempFile = File(destFile.parentFile, "${destFile.name}.part")
        val fullUrl = if (downloadUrl.startsWith("http://") || downloadUrl.startsWith("https://")) {
            downloadUrl
        } else {
            "${baseUrlProvider().trimEnd('/')}/${downloadUrl.trimStart('/')}"
        }
        val req = Request.Builder()
            .url(fullUrl)
            .header("X-TV-Token", tokenProvider())
            .get()
            .build()
        client.newBuilder()
            .readTimeout(120, TimeUnit.SECONDS)
            .build()
            .newCall(req)
            .execute()
            .use { resp ->
                if (!resp.isSuccessful) throw ApiHttpException(resp.code, "Không tải được APK")
                val body = resp.body ?: throw IllegalStateException("Phản hồi APK rỗng")
                val total = body.contentLength()
                val digest = MessageDigest.getInstance("SHA-256")
                var downloaded = 0L
                var lastPct = -1
                body.byteStream().use { input ->
                    tempFile.outputStream().use { output ->
                        val buffer = ByteArray(16 * 1024)
                        while (true) {
                            val read = input.read(buffer)
                            if (read <= 0) break
                            output.write(buffer, 0, read)
                            digest.update(buffer, 0, read)
                            downloaded += read
                            if (total > 0) {
                                val pct = ((downloaded * 100L) / total).toInt().coerceIn(0, 100)
                                if (pct != lastPct) {
                                    lastPct = pct
                                    onProgress(pct)
                                }
                            }
                        }
                    }
                }
                if (expectedSha256.isNotBlank()) {
                    val actual = digest.digest().joinToString("") { "%02x".format(it) }
                    if (!actual.equals(expectedSha256.trim(), ignoreCase = true)) {
                        tempFile.delete()
                        throw IllegalStateException("File APK tải về bị lỗi (sai mã SHA-256).")
                    }
                }
                if (destFile.exists()) destFile.delete()
                if (!tempFile.renameTo(destFile)) {
                    tempFile.copyTo(destFile, overwrite = true)
                    tempFile.delete()
                }
                destFile
            }
    }

    suspend fun requestOvertime(childId: String, requestedMinutes: Int, reason: String): JSONObject =
        withContext(Dispatchers.IO) {
            val obj = JSONObject()
                .put("child_id", childId)
                .put("requested_minutes", requestedMinutes)
                .put("reason", reason)
            val req = reqBuilder("/api/tv/overtime-request")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) {
                    val detail = runCatching { JSONObject(body).optString("detail") }.getOrDefault("")
                    throw IllegalStateException(detail.ifBlank { "HTTP ${resp.code}" })
                }
                JSONObject(body)
            }
        }

    suspend fun ackMessage(messageId: String) = withContext(Dispatchers.IO) {
        val req = reqBuilder("/api/tv/messages/$messageId/ack")
            .post("{}".toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }

    suspend fun sendHeartbeat(
        mode: String,
        activeChildId: String?,
        activeAppPkg: String?,
        activeAppLabel: String?,
        sessionRemainingSec: Int,
        adultMode: Boolean,
        apkVersion: String,
        accessibilityEnabled: Boolean? = null,
        overlayEnabled: Boolean? = null,
        usageStatsEnabled: Boolean? = null,
        appDeltaSec: Int = 0,
        deviceType: String? = null
    ): TvLicenseInfo? = withContext(Dispatchers.IO) {
        val obj = JSONObject()
            .put("mode", mode)
            .put("active_child_id", activeChildId ?: JSONObject.NULL)
            .put("active_app_package", activeAppPkg ?: JSONObject.NULL)
            .put("active_app_label", activeAppLabel ?: JSONObject.NULL)
            .put("session_remaining_sec", sessionRemainingSec.coerceAtLeast(0))
            .put("adult_mode", adultMode)
            .put("apk_version", apkVersion)
        if (appDeltaSec > 0) obj.put("app_delta_sec", appDeltaSec.coerceAtMost(300))
        if (!deviceType.isNullOrBlank()) obj.put("device_type", deviceType)
        accessibilityEnabled?.let { obj.put("accessibility_enabled", it) }
        overlayEnabled?.let { obj.put("overlay_enabled", it) }
        usageStatsEnabled?.let { obj.put("usage_stats_enabled", it) }
        val req = reqBuilder("/api/tv/heartbeat")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching {
            client.newCall(req).execute().use { resp ->
                if (resp.code == 401) onUnauthorized?.invoke()
                if (!resp.isSuccessful) return@use null
                val body = resp.body?.string().orEmpty()
                JsonParsers.parseHeartbeatLicense(body)
            }
        }.getOrNull()
    }

    suspend fun syncApps(apps: List<Pair<String, String>>) = withContext(Dispatchers.IO) {
        val arr = JSONArray()
        apps.forEach { (pkg, label) ->
            arr.put(JSONObject().put("package_name", pkg).put("label", label))
        }
        val obj = JSONObject().put("apps", arr)
        val req = reqBuilder("/api/tv/apps/sync")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
    }

    fun openWebSocket(
        onEvent: (event: String, payload: JSONObject) -> Unit,
        onOpen: () -> Unit,
        onClosed: () -> Unit
    ): WebSocket {
        val base = baseUrlProvider().trimEnd('/')
        val wsBase = when {
            base.startsWith("https://") -> "wss://" + base.removePrefix("https://")
            base.startsWith("http://") -> "ws://" + base.removePrefix("http://")
            else -> "ws://$base"
        }
        // Never put the token in the URL: web servers write URLs to their logs.
        val request = Request.Builder()
            .url("$wsBase/ws/tv")
            .header("X-TV-Token", tokenProvider())
            .build()
        return client.newWebSocket(
            request,
            object : WebSocketListener() {
                override fun onOpen(webSocket: WebSocket, response: Response) {
                    onOpen()
                }

                override fun onMessage(webSocket: WebSocket, text: String) {
                    runCatching {
                        val obj = JSONObject(text)
                        val event = obj.optString("event")
                        val payload = obj.optJSONObject("payload") ?: JSONObject()
                        if (event.isNotEmpty() && event != "pong") {
                            onEvent(event, payload)
                        }
                    }
                }

                override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                    onClosed()
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    onClosed()
                }
            }
        )
    }
}
