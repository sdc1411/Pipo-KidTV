package com.pipo.kidtv

import com.pipo.kidtv.data.JsonParsers
import com.pipo.kidtv.data.QuizResultItem
import com.pipo.kidtv.data.StarScoring
import org.junit.Assert.assertEquals
import org.junit.Test

class RewardScoringTest {
    @Test
    fun perfectRoundScores25Stars() {
        val results = List(5) { QuizResultItem("q$it", "math", "Tính nhẩm", isCorrect = true, isMakeup = false) }
        val score = StarScoring.compute(results, baseGoal = 5)
        assertEquals(5, score.primaryCorrect)
        assertEquals(0, score.makeupCorrect)
        assertEquals(0, score.wrongCount)
        assertEquals(25, score.starsEarned)
    }

    @Test
    fun oneWrongOneMakeupScores21Stars() {
        val results = listOf(
            QuizResultItem("q1", "math", "T", true, false),
            QuizResultItem("q2", "math", "T", true, false),
            QuizResultItem("q3", "math", "T", true, false),
            QuizResultItem("q4", "math", "T", true, false),
            QuizResultItem("w1", "math", "T", false, false),
            QuizResultItem("m1", "math", "T", true, true)
        )
        val score = StarScoring.compute(results, baseGoal = 5)
        assertEquals(21, score.starsEarned)
    }

    @Test
    fun twoWrongsTwoMakeupsScores17Stars() {
        val results = listOf(
            QuizResultItem("q1", "math", "T", true, false),
            QuizResultItem("q2", "math", "T", true, false),
            QuizResultItem("q3", "math", "T", true, false),
            QuizResultItem("w1", "math", "T", false, false),
            QuizResultItem("w2", "math", "T", false, false),
            QuizResultItem("m1", "math", "T", true, true),
            QuizResultItem("m2", "math", "T", true, true)
        )
        val score = StarScoring.compute(results, baseGoal = 5)
        assertEquals(17, score.starsEarned)
    }

    @Test
    fun excessiveWrongsFloorAtZero() {
        val results = List(10) { QuizResultItem("w$it", "math", "T", false, false) } +
            List(5) { QuizResultItem("m$it", "math", "T", true, true) }
        val score = StarScoring.compute(results, baseGoal = 5)
        assertEquals(0, score.starsEarned)
    }

    @Test
    fun parsesAvatarUrlRewardsAndRedemptionsFromBootstrap() {
        val raw = """
            {
              "server_time": "2026-12-29T17:00:00",
              "profiles": [
                {
                  "id": "na",
                  "name": "Bé Na",
                  "avatar": "👧",
                  "avatar_url": "/api/media/avatar_na_12345678.png",
                  "stars": 80
                }
              ],
              "subjects": [],
              "rewards": [
                {
                  "id": "rw_tv15",
                  "title": "+15 phút xem TV",
                  "icon": "⏱️",
                  "star_cost": 50,
                  "reward_type": "tv_minutes",
                  "minutes_value": 15,
                  "enabled": true
                }
              ],
              "recent_redemptions": [
                {
                  "id": "rd_1",
                  "child_id": "na",
                  "reward_id": "rw_tv15",
                  "reward_title": "+15 phút xem TV",
                  "reward_icon": "⏱️",
                  "reward_type": "tv_minutes",
                  "star_cost": 50,
                  "minutes_value": 15,
                  "status": "fulfilled",
                  "created_at": "2026-12-29T16:50:00"
                }
              ]
            }
        """.trimIndent()
        val parsed = JsonParsers.parseBootstrap(raw)
        assertEquals("/api/media/avatar_na_12345678.png", parsed.profiles[0].avatarUrl)
        assertEquals(1, parsed.rewards.size)
        assertEquals("tv_minutes", parsed.rewards[0].rewardType)
        assertEquals(1, parsed.redemptions.size)
        assertEquals("fulfilled", parsed.redemptions[0].status)
    }
}
