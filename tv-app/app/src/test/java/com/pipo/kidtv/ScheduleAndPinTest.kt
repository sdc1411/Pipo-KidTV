package com.pipo.kidtv

import com.pipo.kidtv.data.BlockedSchedule
import com.pipo.kidtv.data.PinVerifier
import com.pipo.kidtv.data.TvAppRule
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.guard.ScheduleEvaluator
import com.pipo.kidtv.guard.TvTtsSpeaker
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

class ScheduleAndPinTest {
    @Test
    fun testOvernightBlockedSchedule() {
        val bed = BlockedSchedule(
            id = "bed1",
            label = "Giờ ngủ",
            startHhmm = "21:00",
            endHhmm = "07:00",
            daysMask = 1, // Monday only
            enabled = true
        )
        assertTrue(ScheduleEvaluator.isInSchedule(22, 30, dayOfWeekMon0 = 0, bed))
        assertTrue(ScheduleEvaluator.isInSchedule(6, 15, dayOfWeekMon0 = 1, bed)) // Tuesday early morning
        assertFalse(ScheduleEvaluator.isInSchedule(7, 0, dayOfWeekMon0 = 1, bed))
        assertFalse(ScheduleEvaluator.isInSchedule(14, 0, dayOfWeekMon0 = 0, bed))
    }

    @Test
    fun testSmartBlacklistAppBlocking() {
        val profile = TvProfile(
            id = "na", name = "Bé Na", grade = "Lớp 4", gradeGroup = "Lớp 3–5",
            avatar = "👧", colorHex = "#E41E66", bgSoftHex = "#FCE7F3",
            stars = 0, streak = 0, unlockMode = "session", questionsToUnlock = 5,
            sessionDurationMin = 30, wrongPenaltyExtraQ = 1, wrongLockSec = 2,
            weekdayLimitMin = 60, weekendLimitMin = 120, maxOvertimePerDay = 2,
            allowEarnByQuiz = true, childPinEnabled = false, childPin = "",
            todayUsedMin = 0, todayLimitMin = 60, todayRemainingMin = 60,
            blockedSchedules = emptyList(),
            apps = listOf(
                TvAppRule("com.android.vending", "CH Play", isSystemLocked = false, allowed = false),
                TvAppRule("com.google.android.youtube.tv", "YouTube", isSystemLocked = false, allowed = true)
            )
        )
        assertTrue(ScheduleEvaluator.isPackageBlocked("com.android.settings", profile, adultMode = false))
        assertTrue(ScheduleEvaluator.isPackageBlocked("com.android.tv.settings", profile, adultMode = false))
        assertTrue(ScheduleEvaluator.isPackageBlocked("com.android.vending", profile, adultMode = false))
        assertFalse(ScheduleEvaluator.isPackageBlocked("com.google.android.youtube.tv", profile, adultMode = false))
        assertFalse(ScheduleEvaluator.isPackageBlocked("com.android.settings", profile, adultMode = true))
    }

    @Test
    fun testOfflinePbkdf2PinVerifier() {
        val salt = "0123456789abcdef"
        val iterations = 1000
        val spec = PBEKeySpec("5678".toCharArray(), salt.toByteArray(Charsets.UTF_8), iterations, 256)
        val digestHex = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
            .generateSecret(spec).encoded.joinToString("") { "%02x".format(it) }
        val stored = "pbkdf2_sha256\$$iterations\$$salt\$$digestHex"

        assertTrue(PinVerifier.verifyPbkdf2Sha256("5678", stored))
        assertFalse(PinVerifier.verifyPbkdf2Sha256("1234", stored))
    }

    @Test
    fun testVietnameseMathTtsFormatting() {
        val spoken = TvTtsSpeaker.formatVietnameseForTts("(24 + 16) × 3 − 18 = ?")
        assertEquals("(24 cộng 16) nhân 3 trừ 18 bằng", spoken)
        val sq = TvTtsSpeaker.formatVietnameseForTts("5² − 3² = ?")
        assertEquals("5 bình phương trừ 3 bình phương bằng", sq)
    }

    @Test
    fun colonIsReadAsDivisionOnlyBetweenOperands() {
        fun spoken(s: String) = TvTtsSpeaker.formatVietnameseForTts(s)
        assertEquals("Tính, 24 chia 6 bằng", spoken("Tính: 24 : 6 = ?"))
        assertEquals("(8 cộng 4) chia 2 bằng", spoken("(8 + 4) : 2 = ?"))
        assertEquals("x chia 3 bằng 5", spoken("x : 3 = 5"))
        assertEquals("48 chia 6 bằng", spoken("48:6 = ?"))
        assertEquals("Câu 1, 5 quả táo", spoken("Câu 1: 5 quả táo"))
        assertEquals("Tìm x, x cộng 3 bằng 5", spoken("Tìm x: x + 3 = 5"))
        assertEquals("Mẹ nhắn, 7 giờ 30 đi ngủ nhé", spoken("Mẹ nhắn: 7:30 đi ngủ nhé"))
    }

    @Test
    fun symbolsOfExamQuestionsAreReadAsWords() {
        fun spoken(s: String) = TvTtsSpeaker.formatVietnameseForTts(s)
        assertEquals(
            "Số thích hợp điền vào ô trống để hỏi chấm cộng 275 bằng 640 là",
            spoken("Số thích hợp điền vào ô trống để ? + 275 = 640 là:"),
        )
        assertEquals("Số thích hợp là, 42 chia ô trống bằng 7", spoken("Số thích hợp là: 42 : ☐ = 7"))
        assertEquals("42 chia hỏi chấm bằng 7", spoken("42 : ? = 7"))
        assertEquals("ô trống nhân 5 bằng 655 trừ 155", spoken("☐ x 5 = 655 - 155"))
        assertEquals("Giá trị của biểu thức 936 chia 4 trừ 125 là", spoken("Giá trị của biểu thức 936 : 4 – 125 là:"))
        assertEquals("800 trừ chấm chấm bằng 350", spoken("800 – ..... = 350"))
        assertEquals("Số nào lớn nhất", spoken("Số nào lớn nhất?"))
        assertEquals("2 nhân 4 nhân 3 bằng", spoken("2·4·3 = ?"))
        assertEquals("5 lớn hơn 3", spoken("5 > 3"))
        assertEquals("Bé 6 - 8 tuổi ngủ lúc 21 giờ", spoken("Bé 6 - 8 tuổi ngủ lúc 21:00"))
        assertEquals("Từ nào chỉ hoạt động", spoken("Từ nào chỉ hoạt động :"))
        for (s in listOf("a : b", "Đề 1:5", "Chọn: A: 1", ":", "Lan nói : \"Chào\"")) {
            assertFalse(s, spoken(s).contains(":"))
        }
    }
}
