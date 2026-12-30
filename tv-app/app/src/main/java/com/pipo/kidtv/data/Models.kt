package com.pipo.kidtv.data

import org.json.JSONArray
import org.json.JSONObject

enum class TvMode {
    SETUP,
    LOCK,
    QUIZ,
    QUIZ_SUMMARY,
    REWARD_STORE,
    WATCH,
    TIMEOUT,
    BEDTIME,
    ADULT,
    LICENSE_SOFT
}

data class TvLicenseInfo(
    val status: String = "active", // active | expired | suspended
    val familyName: String = "",
    val expiresAt: String? = null,
    val canUnlockWithPin: Boolean = true,
    val message: String = ""
) {
    val isActive: Boolean
        get() = status.equals("active", ignoreCase = true)
}

data class BlockedSchedule(
    val id: String,
    val label: String,
    val startHhmm: String,
    val endHhmm: String,
    val daysMask: Int,
    val enabled: Boolean
)

data class TvAppRule(
    val packageName: String,
    val label: String,
    val isSystemLocked: Boolean,
    val allowed: Boolean
)

data class TvSubject(
    val id: String,
    val name: String,
    val icon: String,
    val colorHex: String,
    val bgHex: String,
    val ttsEnabled: Boolean
)

data class TvProfile(
    val id: String,
    val name: String,
    val grade: String,
    val gradeGroup: String,
    val quizGrades: List<String> = emptyList(),
    val avatar: String,
    val avatarUrl: String = "",
    val colorHex: String,
    val bgSoftHex: String,
    val stars: Int,
    val streak: Int,
    val unlockMode: String,
    val requireQuizToUnlock: Boolean = true,
    val questionsToUnlock: Int,
    val sessionDurationMin: Int,
    val wrongPenaltyExtraQ: Int,
    val wrongLockSec: Int,
    val weekdayLimitMin: Int,
    val weekendLimitMin: Int,
    val maxOvertimePerDay: Int,
    val allowEarnByQuiz: Boolean,
    val childPinEnabled: Boolean,
    val childPin: String,
    val childPinHash: String = "",
    val childPinLength: Int = 0,
    val childPinSet: Boolean = false,
    val starRewardTarget: Int = 50,
    val starRewardMin: Int = 15,
    val pinnedExamPacks: List<String> = emptyList(),
    val todayUsedMin: Int,
    val todayLimitMin: Int,
    val todayRemainingMin: Int,
    val todayUsedSec: Int = todayUsedMin * 60,
    val blockedSchedules: List<BlockedSchedule>,
    val apps: List<TvAppRule>
)

data class QuizQuestion(
    val id: String,
    val subjectId: String,
    val gradeGroup: String,
    val topic: String,
    val prompt: String,
    val options: List<String>,
    val answerIndex: Int,
    val explain: String,
    val ttsText: String?,
    val imageUrl: String? = null,
    val examPack: String = ""
)

data class QuizResultItem(
    val questionId: String,
    val subjectId: String,
    val topic: String,
    val isCorrect: Boolean,
    val isMakeup: Boolean = false
)

data class RewardItem(
    val id: String,
    val title: String,
    val icon: String,
    val description: String,
    val starCost: Int,
    val rewardType: String, // physical | tv_minutes
    val minutesValue: Int,
    val childId: String,
    val enabled: Boolean = true,
    val sortOrder: Int = 0
)

data class RewardRedemption(
    val id: String,
    val childId: String,
    val rewardId: String,
    val rewardTitle: String,
    val rewardIcon: String,
    val rewardType: String,
    val starCost: Int,
    val minutesValue: Int,
    val status: String, // pending | fulfilled | rejected
    val createdAt: String
)

data class QuizStarScore(
    val primaryCorrect: Int,
    val makeupCorrect: Int,
    val creditedMakeup: Int,
    val wrongCount: Int,
    val rawStars: Int,
    val starsEarned: Int
)

data class QuizSummaryData(
    val childId: String,
    val baseGoal: Int,
    val primaryCorrect: Int,
    val makeupCorrect: Int,
    val wrongCount: Int,
    val starsEarned: Int,
    val totalStars: Int,
    val studyOnly: Boolean = true
)

object StarScoring {
    /** New anti-farming star rule: +5 primary correct, -1 wrong, +2 makeup correct (capped by wrongs). */
    fun compute(results: List<QuizResultItem>, baseGoal: Int): QuizStarScore {
        val goal = baseGoal.coerceAtLeast(1)
        val wrongCount = results.count { !it.isCorrect }
        val explicitMakeup = results.count { it.isCorrect && it.isMakeup }
        val explicitPrimary = results.count { it.isCorrect && !it.isMakeup }

        val primaryCorrect: Int
        val makeupCorrect: Int
        val creditedMakeup: Int

        if (wrongCount > 0) {
            if (explicitMakeup > 0) {
                val maxPrimary = (goal - wrongCount).coerceAtLeast(0)
                if (explicitPrimary > maxPrimary && explicitPrimary + explicitMakeup > goal) {
                    val overflow = explicitPrimary - maxPrimary
                    primaryCorrect = maxPrimary
                    makeupCorrect = explicitMakeup + overflow
                } else {
                    primaryCorrect = explicitPrimary
                    makeupCorrect = explicitMakeup
                }
            } else if (explicitPrimary > goal) {
                primaryCorrect = (goal - wrongCount).coerceAtLeast(0)
                makeupCorrect = explicitPrimary - primaryCorrect
            } else {
                primaryCorrect = explicitPrimary
                makeupCorrect = 0
            }
            creditedMakeup = makeupCorrect.coerceAtMost(wrongCount)
        } else {
            primaryCorrect = explicitPrimary + explicitMakeup
            makeupCorrect = 0
            creditedMakeup = 0
        }

        val raw = primaryCorrect * 5 + creditedMakeup * 2 - wrongCount
        return QuizStarScore(
            primaryCorrect = primaryCorrect,
            makeupCorrect = makeupCorrect,
            creditedMakeup = creditedMakeup,
            wrongCount = wrongCount,
            rawStars = raw,
            starsEarned = raw.coerceAtLeast(0)
        )
    }
}

data class TvSettings(
    val warn1Min: Int = 5,
    val warn2Min: Int = 1,
    val showMiniTimer: Boolean = true,
    val ttsWarning: Boolean = true,
    val sfxEnabled: Boolean = true,
    val ttsReadQuestions: Boolean = true,
    val ttsReadExplain: Boolean = true,
    val standbySec: Int = 60,
    val hdmiCecEnabled: Boolean = true,
    val adultAutoLock: String = "120",
    val parentPinHash: String = "",
    val parentPinLength: Int = 0 // 0 = unknown
)

data class BootstrapData(
    val profiles: List<TvProfile>,
    val subjects: List<TvSubject>,
    val settings: TvSettings,
    val offlineQuestions: Map<String, List<QuizQuestion>>,
    val serverDate: String = "",
    val rewards: List<RewardItem> = emptyList(),
    val redemptions: List<RewardRedemption> = emptyList(),
    val license: TvLicenseInfo = TvLicenseInfo()
)

data class IncomingTvMessage(
    val id: String,
    val sender: String,
    val text: String,
    val displayType: String,
    val tts: Boolean,
    val durationSec: Int
)

data class AppUpdateInfo(
    val versionCode: Int,
    val versionName: String,
    val apkAvailable: Boolean,
    val downloadUrl: String,
    val apkSizeBytes: Long = 0L,
    val apkSha256: String = ""
)

data class OvertimeStatus(
    val state: String = "idle", // idle | waiting | approved | denied | error | notice
    val requestId: String? = null,
    val requestedMinutes: Int = 10,
    val approvedMinutes: Int? = null,
    val reason: String = "",
    val detail: String = ""
)

object JsonParsers {
    fun parseLicense(obj: JSONObject?): TvLicenseInfo {
        if (obj == null) return TvLicenseInfo()
        val rawExpires = if (obj.isNull("expires_at")) null else obj.optString("expires_at", "").ifBlank { null }
        return TvLicenseInfo(
            status = obj.optString("status", "active").ifBlank { "active" },
            familyName = obj.optString("family_name", ""),
            expiresAt = rawExpires,
            canUnlockWithPin = obj.optBoolean("can_unlock_with_pin", true),
            message = obj.optString("message", "")
        )
    }

    fun parseHeartbeatLicense(raw: String): TvLicenseInfo? = runCatching {
        val obj = JSONObject(raw)
        if (!obj.has("license") || obj.isNull("license")) null
        else parseLicense(obj.optJSONObject("license"))
    }.getOrNull()

    fun parseBootstrap(raw: String): BootstrapData {
        val root = JSONObject(raw)
        val profilesArr = root.optJSONArray("profiles") ?: JSONArray()
        val profiles = buildList {
            for (i in 0 until profilesArr.length()) {
                add(parseProfile(profilesArr.getJSONObject(i)))
            }
        }
        val subjectsArr = root.optJSONArray("subjects") ?: JSONArray()
        val subjects = buildList {
            for (i in 0 until subjectsArr.length()) {
                val s = subjectsArr.getJSONObject(i)
                add(
                    TvSubject(
                        id = s.getString("id"),
                        name = s.getString("name"),
                        icon = s.optString("icon", "📘"),
                        colorHex = s.optString("color", "#E41E66"),
                        bgHex = s.optString("bg", "#FCE7F3"),
                        ttsEnabled = s.optBoolean("tts_enabled", false)
                    )
                )
            }
        }
        val sObj = root.optJSONObject("settings") ?: JSONObject()
        val settings = TvSettings(
            warn1Min = sObj.optInt("warn1_min", 5),
            warn2Min = sObj.optInt("warn2_min", 1),
            showMiniTimer = sObj.optBoolean("show_mini_timer", true),
            ttsWarning = sObj.optBoolean("tts_warning", true),
            sfxEnabled = sObj.optBoolean("sfx_enabled", true),
            ttsReadQuestions = sObj.optBoolean("tts_read_questions", true),
            ttsReadExplain = sObj.optBoolean("tts_read_explain", true),
            standbySec = sObj.optInt("standby_sec", 60),
            hdmiCecEnabled = sObj.optBoolean("hdmi_cec_enabled", true),
            adultAutoLock = sObj.optString("adult_auto_lock", "120"),
            parentPinHash = sObj.optString("parent_pin_hash", ""),
            parentPinLength = sObj.optInt("parent_pin_length", 0)
        )
        val offObj = root.optJSONObject("offline_questions") ?: JSONObject()
        val offMap = mutableMapOf<String, List<QuizQuestion>>()
        val keys = offObj.keys()
        while (keys.hasNext()) {
            val k = keys.next()
            offMap[k] = parseQuestionList(offObj.optJSONArray(k) ?: JSONArray())
        }
        val rewards = parseRewardList(root.optJSONArray("rewards") ?: JSONArray())
        val redemptions = parseRedemptionList(root.optJSONArray("recent_redemptions") ?: JSONArray())
        return BootstrapData(
            profiles = profiles,
            subjects = subjects,
            settings = settings,
            offlineQuestions = offMap,
            serverDate = root.optString("server_time").take(10),
            rewards = rewards,
            redemptions = redemptions,
            license = parseLicense(root.optJSONObject("license"))
        )
    }

    fun parseRewardList(arr: JSONArray): List<RewardItem> = buildList {
        for (i in 0 until arr.length()) {
            val r = arr.getJSONObject(i)
            add(
                RewardItem(
                    id = r.optString("id", ""),
                    title = r.optString("title", ""),
                    icon = r.optString("icon", "🎁"),
                    description = r.optString("description", ""),
                    starCost = r.optInt("star_cost", 50),
                    rewardType = r.optString("reward_type", "physical"),
                    minutesValue = r.optInt("minutes_value", 0),
                    childId = r.optString("child_id", ""),
                    enabled = r.optBoolean("enabled", true),
                    sortOrder = r.optInt("sort_order", i)
                )
            )
        }
    }

    fun parseRedemptionList(arr: JSONArray): List<RewardRedemption> = buildList {
        for (i in 0 until arr.length()) {
            val r = arr.getJSONObject(i)
            add(
                RewardRedemption(
                    id = r.optString("id", ""),
                    childId = r.optString("child_id", ""),
                    rewardId = r.optString("reward_id", ""),
                    rewardTitle = r.optString("reward_title", ""),
                    rewardIcon = r.optString("reward_icon", "🎁"),
                    rewardType = r.optString("reward_type", "physical"),
                    starCost = r.optInt("star_cost", 0),
                    minutesValue = r.optInt("minutes_value", 0),
                    status = r.optString("status", "pending"),
                    createdAt = r.optString("created_at", "")
                )
            )
        }
    }

    private fun parseProfile(o: JSONObject): TvProfile {
        val schedArr = o.optJSONArray("blocked_schedules") ?: JSONArray()
        val schedules = buildList {
            for (i in 0 until schedArr.length()) {
                val s = schedArr.getJSONObject(i)
                add(
                    BlockedSchedule(
                        id = s.getString("id"),
                        label = s.optString("label", ""),
                        startHhmm = s.getString("start_hhmm"),
                        endHhmm = s.getString("end_hhmm"),
                        daysMask = s.optInt("days_mask", 127),
                        enabled = s.optBoolean("enabled", true)
                    )
                )
            }
        }
        val appsArr = o.optJSONArray("apps") ?: JSONArray()
        val apps = buildList {
            for (i in 0 until appsArr.length()) {
                val a = appsArr.getJSONObject(i)
                add(
                    TvAppRule(
                        packageName = a.getString("package_name"),
                        label = a.optString("label", a.getString("package_name")),
                        isSystemLocked = a.optBoolean("is_system_locked", false),
                        allowed = a.optBoolean("allowed", true)
                    )
                )
            }
        }
        val qgArr = o.optJSONArray("quiz_grades") ?: JSONArray()
        val quizGrades = buildList {
            for (i in 0 until qgArr.length()) {
                val item = qgArr.optString(i, "")
                if (item.isNotBlank()) add(item)
            }
        }
        val pinArr = o.optJSONArray("pinned_exam_packs") ?: JSONArray()
        val pinnedExamPacks = buildList {
            for (i in 0 until pinArr.length()) {
                val item = pinArr.optString(i, "")
                if (item.isNotBlank()) add(item)
            }
        }
        return TvProfile(
            id = o.getString("id"),
            name = o.getString("name"),
            grade = o.optString("grade", ""),
            gradeGroup = o.optString("grade_group", "Lớp 4"),
            quizGrades = quizGrades,
            avatar = o.optString("avatar", "👧"),
            avatarUrl = o.optString("avatar_url", ""),
            colorHex = o.optString("color", "#E41E66"),
            bgSoftHex = o.optString("bg_soft", "#FCE7F3"),
            stars = o.optInt("stars", 0),
            streak = o.optInt("streak", 0),
            unlockMode = o.optString("unlock_mode", "session"),
            requireQuizToUnlock = o.optBoolean("require_quiz_to_unlock", true),
            questionsToUnlock = o.optInt("questions_to_unlock", 5),
            sessionDurationMin = o.optInt("session_duration_min", 30),
            wrongPenaltyExtraQ = o.optInt("wrong_penalty_extra_q", 1),
            wrongLockSec = o.optInt("wrong_lock_sec", 2),
            weekdayLimitMin = o.optInt("weekday_limit_min", 60),
            weekendLimitMin = o.optInt("weekend_limit_min", 120),
            maxOvertimePerDay = o.optInt("max_overtime_per_day", 2),
            allowEarnByQuiz = o.optBoolean("allow_earn_by_quiz", true),
            childPinEnabled = o.optBoolean("child_pin_enabled", false),
            childPin = o.optString("child_pin", ""),
            childPinHash = o.optString("child_pin_hash", ""),
            childPinLength = o.optInt("child_pin_length", 0),
            childPinSet = o.optBoolean("child_pin_set", false) ||
                o.optString("child_pin_hash", "").isNotEmpty() ||
                o.optString("child_pin", "").isNotEmpty(),
            starRewardTarget = o.optInt("star_reward_target", 50),
            starRewardMin = o.optInt("star_reward_min", 15),
            pinnedExamPacks = pinnedExamPacks,
            todayUsedMin = o.optInt("today_used_min", 0),
            todayLimitMin = o.optInt("today_limit_min", 60),
            todayRemainingMin = o.optInt("today_remaining_min", 60),
            todayUsedSec = o.optInt("today_used_seconds", o.optInt("today_used_min", 0) * 60),
            blockedSchedules = schedules,
            apps = apps
        )
    }

    fun parseQuestionList(arr: JSONArray): List<QuizQuestion> = buildList {
        for (i in 0 until arr.length()) {
            val q = arr.getJSONObject(i)
            val optsArr = q.optJSONArray("options") ?: JSONArray()
            val opts = buildList {
                for (j in 0 until optsArr.length()) {
                    add(optsArr.optString(j, ""))
                }
            }
            val ttsRaw = if (q.isNull("tts_text")) null else q.optString("tts_text", "").ifBlank { null }
            val imgRaw = if (q.isNull("image_url")) null else q.optString("image_url", "").ifBlank { null }
            val packRaw = if (q.isNull("exam_pack")) "" else q.optString("exam_pack", "")
            add(
                QuizQuestion(
                    id = q.optString("id", "q_$i"),
                    subjectId = q.optString("subject_id", "math"),
                    gradeGroup = q.optString("grade_group", "Lớp 4"),
                    topic = q.optString("topic", ""),
                    prompt = q.optString("prompt", ""),
                    options = opts,
                    answerIndex = q.optInt("answer_index", 0),
                    explain = q.optString("explain", ""),
                    ttsText = ttsRaw,
                    imageUrl = imgRaw,
                    examPack = packRaw
                )
            )
        }
    }

    fun parseIncomingMessage(o: JSONObject): IncomingTvMessage {
        return IncomingTvMessage(
            id = o.optString("id", ""),
            sender = o.optString("sender", "Bố Mẹ"),
            text = o.optString("text", ""),
            displayType = o.optString("display_type", "banner"),
            tts = o.optBoolean("tts", true),
            durationSec = o.optInt("duration_sec", 20)
        )
    }

    fun parseAppVersion(raw: String): AppUpdateInfo {
        val o = JSONObject(raw)
        return AppUpdateInfo(
            versionCode = o.optInt("version_code", 1),
            versionName = o.optString("version_name", "1.0.0"),
            apkAvailable = o.optBoolean("apk_available", false),
            downloadUrl = o.optString("download_url", "/api/tv/app-apk"),
            apkSizeBytes = o.optLong("apk_size_bytes", 0L),
            apkSha256 = o.optString("apk_sha256", "")
        )
    }
}
