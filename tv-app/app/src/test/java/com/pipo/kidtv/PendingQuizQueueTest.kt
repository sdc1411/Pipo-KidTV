package com.pipo.kidtv

import com.pipo.kidtv.data.ApiHttpException
import com.pipo.kidtv.data.PendingQuizQueue
import com.pipo.kidtv.data.PendingQuizSubmission
import com.pipo.kidtv.data.QuizResultItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PendingQuizQueueTest {
    @Test
    fun onlyDropsSubmissionsTheServerWillNeverAccept() {
        assertTrue(PendingQuizQueue.isPermanentRejection(ApiHttpException(404, "")))
        assertFalse(PendingQuizQueue.isPermanentRejection(ApiHttpException(401, "")))
        assertFalse(PendingQuizQueue.isPermanentRejection(ApiHttpException(503, "")))
        assertFalse(PendingQuizQueue.isPermanentRejection(java.io.IOException("offline")))
    }

    @Test
    fun roundTripsQueuePreservingMakeupFlagAndSubmissionId() {
        val item = PendingQuizSubmission(
            submissionId = "sub-123",
            childId = "na",
            results = listOf(
                QuizResultItem("q1", "math", "Cộng", true, false),
                QuizResultItem("q2", "math", "Cộng", false, false),
                QuizResultItem("q2", "math", "Cộng", true, true)
            ),
            baseGoal = 5,
            earnBonus = false,
            createdAtMs = 1735460000000L
        )
        val encoded = PendingQuizQueue.encode(listOf(item))
        val parsed = PendingQuizQueue.parse(encoded)
        assertEquals(1, parsed.size)
        assertEquals("sub-123", parsed[0].submissionId)
        assertEquals("na", parsed[0].childId)
        assertEquals(3, parsed[0].results.size)
        assertTrue(parsed[0].results[2].isMakeup)
    }

    @Test
    fun enqueueDeduplicatesCapsAtMaxAndRemovesById() {
        var q = emptyList<PendingQuizSubmission>()
        val dup = PendingQuizSubmission("same-id", "na", emptyList(), 5)
        q = PendingQuizQueue.enqueue(q, dup)
        q = PendingQuizQueue.enqueue(q, dup)
        assertEquals(1, q.size)

        for (i in 1..25) {
            q = PendingQuizQueue.enqueue(
                q,
                PendingQuizSubmission("id-$i", "na", emptyList(), 5)
            )
        }
        assertEquals(PendingQuizQueue.MAX_ITEMS, q.size)
        assertEquals("id-25", q.last().submissionId)

        val trimmed = PendingQuizQueue.removeById(q, "id-25")
        assertEquals(PendingQuizQueue.MAX_ITEMS - 1, trimmed.size)
        assertTrue(trimmed.none { it.submissionId == "id-25" })
    }
}
