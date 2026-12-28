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
import java.util.concurrent.TimeUnit

class ApiHttpException(val code: Int, body: String) : IllegalStateException("HTTP $code: $body")

class KidTvApi(
    private val baseUrlProvider: () -> String,
    private val tokenProvider: () -> String
) {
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

    suspend fun fetchBootstrapRaw(): String = withContext(Dispatchers.IO) {
        val req = reqBuilder("/api/tv/bootstrap").get().build()
        client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) throw IllegalStateException("HTTP ${resp.code}: $body")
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
            if (!resp.isSuccessful) return@withContext false
            JSONObject(resp.body?.string().orEmpty()).optBoolean("ok", false)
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
        excludeIds: List<String> = emptyList()
    ): List<QuizQuestion> = withContext(Dispatchers.IO) {
        val obj = JSONObject().put("child_id", childId).put("count", count)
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

    suspend fun completeQuiz(childId: String, results: List<QuizResultItem>): JSONObject =
        withContext(Dispatchers.IO) {
            val arr = JSONArray()
            results.forEach {
                arr.put(
                    JSONObject()
                        .put("question_id", it.questionId)
                        .put("subject_id", it.subjectId)
                        .put("topic", it.topic)
                        .put("is_correct", it.isCorrect)
                )
            }
            val obj = JSONObject()
                .put("child_id", childId)
                .put("results", arr)
                .put("grant_session", true)
            val req = reqBuilder("/api/tv/quiz/complete")
                .post(obj.toString().toRequestBody(jsonMedia))
                .build()
            client.newCall(req).execute().use { resp ->
                val body = resp.body?.string().orEmpty()
                if (!resp.isSuccessful) throw IllegalStateException("HTTP ${resp.code}")
                JSONObject(body)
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
        apkVersion: String
    ) = withContext(Dispatchers.IO) {
        val obj = JSONObject()
            .put("mode", mode)
            .put("active_child_id", activeChildId ?: JSONObject.NULL)
            .put("active_app_package", activeAppPkg ?: JSONObject.NULL)
            .put("active_app_label", activeAppLabel ?: JSONObject.NULL)
            .put("session_remaining_sec", sessionRemainingSec.coerceAtLeast(0))
            .put("adult_mode", adultMode)
            .put("apk_version", apkVersion)
        val req = reqBuilder("/api/tv/heartbeat")
            .post(obj.toString().toRequestBody(jsonMedia))
            .build()
        runCatching { client.newCall(req).execute().close() }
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
