package com.pipo.kidtv.data

import org.json.JSONArray
import org.json.JSONObject

data class PendingQuizSubmission(
    val submissionId: String,
    val childId: String,
    val results: List<QuizResultItem>,
    val baseGoal: Int,
    val earnBonus: Boolean = false,
    val createdAtMs: Long = System.currentTimeMillis()
)

object PendingQuizQueue {
    const val MAX_ITEMS = 20

    /** The server will never accept this submission, e.g. the child's profile was deleted. */
    fun isPermanentRejection(err: Throwable?): Boolean =
        err is ApiHttpException && err.code in setOf(400, 404, 422)

    fun parse(raw: String?): List<PendingQuizSubmission> {
        if (raw.isNullOrBlank()) return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            buildList {
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val subId = o.optString("submission_id", "")
                    val childId = o.optString("child_id", "")
                    if (subId.isBlank() || childId.isBlank()) continue
                    val resArr = o.optJSONArray("results") ?: JSONArray()
                    val results = buildList {
                        for (j in 0 until resArr.length()) {
                            val r = resArr.optJSONObject(j) ?: continue
                            add(
                                QuizResultItem(
                                    questionId = r.optString("question_id", ""),
                                    subjectId = r.optString("subject_id", "math"),
                                    topic = r.optString("topic", ""),
                                    isCorrect = r.optBoolean("is_correct", false),
                                    isMakeup = r.optBoolean("is_makeup", false)
                                )
                            )
                        }
                    }
                    add(
                        PendingQuizSubmission(
                            submissionId = subId,
                            childId = childId,
                            results = results,
                            baseGoal = o.optInt("base_goal", 5).coerceAtLeast(1),
                            earnBonus = o.optBoolean("earn_bonus", false),
                            createdAtMs = o.optLong("created_at_ms", 0L)
                        )
                    )
                }
            }
        }.getOrDefault(emptyList())
    }

    fun encode(items: List<PendingQuizSubmission>): String {
        val arr = JSONArray()
        items.forEach { item ->
            val resArr = JSONArray()
            item.results.forEach { r ->
                resArr.put(
                    JSONObject()
                        .put("question_id", r.questionId)
                        .put("subject_id", r.subjectId)
                        .put("topic", r.topic)
                        .put("is_correct", r.isCorrect)
                        .put("is_makeup", r.isMakeup)
                )
            }
            arr.put(
                JSONObject()
                    .put("submission_id", item.submissionId)
                    .put("child_id", item.childId)
                    .put("results", resArr)
                    .put("base_goal", item.baseGoal)
                    .put("earn_bonus", item.earnBonus)
                    .put("created_at_ms", item.createdAtMs)
            )
        }
        return arr.toString()
    }

    fun enqueue(
        existing: List<PendingQuizSubmission>,
        submission: PendingQuizSubmission,
        maxItems: Int = MAX_ITEMS
    ): List<PendingQuizSubmission> {
        if (existing.any { it.submissionId == submission.submissionId }) return existing
        val next = existing + submission
        return if (next.size > maxItems) next.takeLast(maxItems) else next
    }

    fun removeById(
        existing: List<PendingQuizSubmission>,
        submissionId: String
    ): List<PendingQuizSubmission> = existing.filterNot { it.submissionId == submissionId }
}
