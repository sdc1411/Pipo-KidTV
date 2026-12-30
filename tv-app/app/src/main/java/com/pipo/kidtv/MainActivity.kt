package com.pipo.kidtv

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.os.SystemClock
import android.view.inputmethod.InputMethodManager
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.setContent
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.lifecycle.lifecycleScope
import com.pipo.kidtv.data.ApiHttpException
import com.pipo.kidtv.data.KidTvApi
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PendingQuizSubmission
import com.pipo.kidtv.data.PinAttemptLimiter
import com.pipo.kidtv.data.PinLockedException
import com.pipo.kidtv.data.PinVerifier
import com.pipo.kidtv.data.QuestionImageLoader
import com.pipo.kidtv.data.QuizQuestion
import com.pipo.kidtv.data.QuizSummaryData
import com.pipo.kidtv.data.RewardItem
import com.pipo.kidtv.data.StarScoring
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.guard.GuardStateHolder
import com.pipo.kidtv.guard.KidTvGuardService
import com.pipo.kidtv.guard.ScheduleEvaluator
import com.pipo.kidtv.guard.SessionRules
import com.pipo.kidtv.ui.screens.LicenseSoftScreen
import com.pipo.kidtv.ui.screens.LockHomeScreen
import com.pipo.kidtv.ui.screens.PhoneKidScreen
import com.pipo.kidtv.ui.screens.QuizGateScreen
import com.pipo.kidtv.ui.screens.QuizSummaryScreen
import com.pipo.kidtv.ui.screens.RewardStoreScreen
import com.pipo.kidtv.ui.screens.SetupScreen
import com.pipo.kidtv.ui.screens.TimeoutScreen
import com.pipo.kidtv.ui.screens.WatchingScreen
import java.util.Calendar
import java.util.UUID
import com.pipo.kidtv.ui.theme.PipoKidTvTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    companion object {
        const val EXTRA_SERVER_URL = "server_url"
        const val EXTRA_TV_TOKEN = "tv_token"
    }

    private lateinit var store: LocalStore
    private lateinit var api: KidTvApi
    private lateinit var offlinePinLimiter: PinAttemptLimiter
    private val recentShownIdsByChild = mutableMapOf<String, ArrayDeque<String>>()
    private var hasQuizQuestions = false

    private fun recordShownQuestion(childId: String, questionId: String) {
        if (questionId.isBlank()) return
        val deque = recentShownIdsByChild.getOrPut(childId) { ArrayDeque() }
        deque.remove(questionId)
        deque.addLast(questionId)
        while (deque.size > 40) deque.removeFirst()
    }

    private fun recentShownIds(childId: String): List<String> =
        recentShownIdsByChild[childId]?.toList().orEmpty()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = LocalStore(this)
        offlinePinLimiter = PinAttemptLimiter(
            load = store::getPinAttemptState,
            save = store::savePinAttemptState,
            nowElapsedMs = SystemClock::elapsedRealtime
        )
        QuestionImageLoader.init(this)
        api = KidTvApi(
            baseUrlProvider = { GuardStateHolder.current.serverUrl },
            tokenProvider = { GuardStateHolder.current.tvToken }
        )

        // Block Back button while in locked / quiz / timeout modes
        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    val m = GuardStateHolder.current.mode
                    if (m == TvMode.REWARD_STORE || m == TvMode.QUIZ_SUMMARY) {
                        GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                    } else if (m == TvMode.QUIZ && !hasQuizQuestions) {
                        GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                    }
                    if (m == TvMode.WATCH || m == TvMode.LICENSE_SOFT) KidTvGuardService.instance?.continueWatching()
                    // LOCK, TIMEOUT, BEDTIME deliberately ignore Back; active QUIZ uses BackHandler confirm dialog
                }
            }
        )

        applyProvisioningExtras(intent)
        KidTvGuardService.start(this)

        setContent {
            PipoKidTvTheme {
                val ui by GuardStateHolder.state.collectAsState()
                var setupError by remember { mutableStateOf<String?>(null) }
                var pairingBusy by remember { mutableStateOf(false) }
                var quizQuestions by remember { mutableStateOf<List<QuizQuestion>>(emptyList()) }
                var quizSessionKey by remember { mutableIntStateOf(0) }
                var quizEarnBonus by remember { mutableStateOf(false) }
                var quizStudyOnly by remember { mutableStateOf(false) }
                var quizSubjectId by remember { mutableStateOf<String?>(null) }
                var storeNotice by remember { mutableStateOf<String?>(null) }
                var redeemingStars by remember { mutableStateOf(false) }
                var openingQuiz by remember { mutableStateOf(false) }
                var checkingLicense by remember { mutableStateOf(false) }

                LaunchedEffect(quizQuestions) {
                    hasQuizQuestions = quizQuestions.isNotEmpty()
                }

                LaunchedEffect(ui.mode) {
                    if (ui.mode != TvMode.SETUP) {
                        hideSoftKeyboard()
                    }
                }

                fun initialQuizFetchCount(questionsToUnlock: Int): Int =
                    (questionsToUnlock * 3).coerceIn(15, 30)

                suspend fun openQuiz(
                    profile: TvProfile,
                    earnBonus: Boolean = false,
                    studyOnly: Boolean = false,
                    subjectId: String? = null
                ) {
                    if (openingQuiz) return
                    openingQuiz = true
                    try {
                        quizEarnBonus = earnBonus
                        quizStudyOnly = studyOnly
                        quizSubjectId = subjectId
                        val exclude = recentShownIds(profile.id)
                        val fetched = runCatching {
                            api.startQuiz(
                                childId = profile.id,
                                count = initialQuizFetchCount(profile.questionsToUnlock),
                                excludeIds = exclude,
                                subjectId = subjectId
                            )
                        }.getOrNull()
                        quizQuestions = if (!fetched.isNullOrEmpty()) {
                            fetched
                        } else {
                            val offlineAll = GuardStateHolder.offlineQuestionsMap[profile.id].orEmpty()
                            val excludeSet = exclude.toSet()
                            val fresh = offlineAll.filter { it.id !in excludeSet }.shuffled()
                            val stale = offlineAll.filter { it.id in excludeSet }.shuffled()
                            fresh + stale
                        }
                        quizSessionKey += 1
                        GuardStateHolder.update { it.copy(activeChildId = profile.id, mode = TvMode.QUIZ) }
                    } finally {
                        openingQuiz = false
                    }
                }

                fun handleRedeemRewardItem(profile: TvProfile, item: RewardItem) {
                    if (redeemingStars) return
                    redeemingStars = true
                    lifecycleScope.launch {
                        runCatching { api.redeemReward(profile.id, item.id) }
                            .onSuccess { resp ->
                                KidTvGuardService.playUnlock()
                                storeNotice = if (item.rewardType == "tv_minutes") {
                                    "🎉 Đã cộng +${resp.optInt("minutes_value", item.minutesValue)} phút xem TV!"
                                } else {
                                    "📩 Đã gửi yêu cầu đổi “${item.title}” tới Bố Mẹ!"
                                }
                                KidTvGuardService.instance?.refreshBootstrapFromServer()
                            }
                            .onFailure { err ->
                                storeNotice = "⚠️ ${err.message ?: "Không đổi được quà."}"
                            }
                        redeemingStars = false
                    }
                }

                fun watchOrTimeout(profile: TvProfile, grantedSec: Int, timeoutNotice: String = "") {
                    if (grantedSec > 0) {
                        KidTvGuardService.instance?.speakVietnamese("Chúc ${profile.name} xem tivi vui vẻ nhé!")
                        KidTvGuardService.instance?.startWatching(profile.id, grantedSec)
                    } else {
                        KidTvGuardService.playTimeout()
                        GuardStateHolder.update { SessionRules.toTimeout(it, timeoutNotice) }
                    }
                }

                fun offlineGrantSec(profile: TvProfile): Int =
                    KidTvGuardService.instance?.offlineGrantSec(profile) ?: 0

                fun handleWatchFlow(profile: TvProfile) {
                    GuardStateHolder.update { it.copy(activeChildId = profile.id) }
                    val cal = Calendar.getInstance()
                    val mon0 = (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7
                    val bedtime = ScheduleEvaluator.isProfileInBedtime(
                        profile,
                        cal.get(Calendar.HOUR_OF_DAY),
                        cal.get(Calendar.MINUTE),
                        mon0
                    )
                    if (bedtime != null) {
                        KidTvGuardService.playTimeout()
                        GuardStateHolder.update { SessionRules.toBedtime(it, bedtime.label) }
                        return
                    }
                    lifecycleScope.launch {
                        if (!profile.requireQuizToUnlock || profile.unlockMode == "daily") {
                            val direct = runCatching { api.unlockDirect(profile.id) }
                            val err = direct.exceptionOrNull()
                            val quizDue = err != null &&
                                (profile.requireQuizToUnlock || (err as? ApiHttpException)?.code == 400)
                            if (!quizDue) {
                                val grantedSec = direct.getOrNull()?.optInt("granted_seconds", 0)
                                    ?: offlineGrantSec(profile)
                                if (grantedSec > 0) KidTvGuardService.playUnlock()
                                watchOrTimeout(profile, grantedSec)
                                return@launch
                            }
                        }
                        openQuiz(profile, earnBonus = false, studyOnly = false)
                    }
                }

                fun verifyParentPinAsync(pin: String, onResult: (ok: Boolean, lockedSec: Int, errorMsg: String?) -> Unit) {
                    lifecycleScope.launch {
                        try {
                            val ok = api.verifyPin(pin)
                            if (ok) offlinePinLimiter.reset()
                            onResult(ok, 0, null)
                        } catch (locked: PinLockedException) {
                            onResult(false, locked.retryAfterSec, locked.message)
                        } catch (_: Exception) {
                            // Offline there is no server limit, so wrong tries are counted on the device.
                            val storedHash = ui.settings.parentPinHash
                            val res = offlinePinLimiter.check {
                                withContext(Dispatchers.Default) { PinVerifier.verifyPbkdf2Sha256(pin, storedHash) }
                            }
                            val msg = if (res.lockedSec > 0) "Nhập sai quá nhiều lần. Thử lại sau ${res.lockedSec}s." else null
                            onResult(res.ok, res.lockedSec, msg)
                        }
                    }
                }

                when (ui.mode) {
                    TvMode.SETUP -> SetupScreen(
                        initialUrl = ui.serverUrl,
                        initialToken = ui.tvToken,
                        errorMessage = setupError,
                        pairing = pairingBusy,
                        onPairByCode = { url, code ->
                            if (url.isBlank() || code.filter(Char::isDigit).length != 6) {
                                setupError = "Vui lòng nhập Server URL và đúng 6 chữ số ghép nối."
                            } else {
                                setupError = null
                                pairingBusy = true
                                lifecycleScope.launch {
                                    runCatching { api.pairWithCode(url, code) }
                                        .onSuccess { resp ->
                                            val issuedToken = resp.optString("device_token", "").trim()
                                            if (issuedToken.isBlank()) {
                                                setupError = "Server không trả về token thiết bị."
                                            } else {
                                                store.saveCredentials(url, issuedToken)
                                                GuardStateHolder.update {
                                                    it.copy(serverUrl = url, tvToken = issuedToken, mode = TvMode.LOCK)
                                                }
                                                startService(
                                                    Intent(this@MainActivity, KidTvGuardService::class.java).apply {
                                                        action = KidTvGuardService.ACTION_REFRESH
                                                    }
                                                )
                                            }
                                        }
                                        .onFailure { err ->
                                            setupError = err.message ?: "Không ghép nối được với server."
                                        }
                                    pairingBusy = false
                                }
                            }
                        },
                        onConnect = { url, token ->
                            if (url.isBlank() || token.isBlank()) {
                                setupError = "Vui lòng nhập đủ Server URL và TV Token."
                            } else {
                                setupError = null
                                lifecycleScope.launch {
                                    store.saveCredentials(url, token)
                                    GuardStateHolder.update {
                                        it.copy(serverUrl = url, tvToken = token, mode = TvMode.LOCK)
                                    }
                                    startService(
                                        Intent(this@MainActivity, KidTvGuardService::class.java).apply {
                                            action = KidTvGuardService.ACTION_REFRESH
                                        }
                                    )
                                }
                            }
                        }
                    )

                    TvMode.QUIZ -> {
                        val active = ui.activeProfile ?: ui.profiles.firstOrNull()
                        if (active != null) {
                            QuizGateScreen(
                                profile = active,
                                subjects = ui.subjects,
                                questions = quizQuestions,
                                sessionKey = quizSessionKey,
                                serverBaseUrl = ui.serverUrl,
                                tvToken = ui.tvToken,
                                autoReadQuestions = ui.settings.ttsReadQuestions,
                                ttsReadExplain = ui.settings.ttsReadExplain,
                                studyOnly = quizStudyOnly,
                                onSpeakEnglish = { text -> KidTvGuardService.instance?.speakEnglish(text) },
                                onSpeakEnglishSlow = { text -> KidTvGuardService.instance?.speakEnglish(text, slow = true) },
                                onSpeakVietnamese = { text -> KidTvGuardService.instance?.speakVietnamese(text) },
                                onNeedMoreQuestions = { excludeIds ->
                                    val merged = (recentShownIds(active.id) + excludeIds).distinct()
                                    runCatching {
                                        api.startQuiz(active.id, 15, merged, subjectId = quizSubjectId)
                                    }.getOrDefault(emptyList())
                                },
                                onQuestionShown = { qid ->
                                    recordShownQuestion(active.id, qid)
                                },
                                onBack = {
                                    KidTvGuardService.instance?.stopSpeaking()
                                    GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                                },
                                onComplete = { results ->
                                    lifecycleScope.launch {
                                        val submissionId = UUID.randomUUID().toString()
                                        val localScore = StarScoring.compute(results, active.questionsToUnlock)
                                        val resp = runCatching {
                                            api.completeQuiz(
                                                childId = active.id,
                                                results = results,
                                                earnBonus = quizEarnBonus,
                                                grantSession = !quizStudyOnly,
                                                baseGoal = active.questionsToUnlock,
                                                submissionId = submissionId
                                            )
                                        }.getOrNull()
                                        if (resp == null) {
                                            KidTvGuardService.instance?.enqueueOfflineQuiz(
                                                PendingQuizSubmission(
                                                    submissionId = submissionId,
                                                    childId = active.id,
                                                    results = results,
                                                    baseGoal = active.questionsToUnlock,
                                                    earnBonus = quizEarnBonus
                                                )
                                            )
                                        }
                                        if (quizStudyOnly) {
                                            val earned = resp?.optInt("stars_earned", localScore.starsEarned) ?: localScore.starsEarned
                                            val totalStars = resp?.optInt("total_stars", active.stars + earned) ?: (active.stars + earned)
                                            val summary = QuizSummaryData(
                                                childId = active.id,
                                                baseGoal = active.questionsToUnlock,
                                                primaryCorrect = resp?.optInt("primary_correct", localScore.primaryCorrect) ?: localScore.primaryCorrect,
                                                makeupCorrect = resp?.optInt("makeup_correct", localScore.makeupCorrect) ?: localScore.makeupCorrect,
                                                wrongCount = resp?.optInt("wrong_count", localScore.wrongCount) ?: localScore.wrongCount,
                                                starsEarned = earned,
                                                totalStars = totalStars,
                                                studyOnly = true
                                            )
                                            GuardStateHolder.update {
                                                it.copy(lastQuizSummary = summary, mode = TvMode.QUIZ_SUMMARY)
                                            }
                                            KidTvGuardService.instance?.refreshBootstrapFromServer()
                                        } else {
                                            val stars = resp?.optInt("stars_earned", localScore.starsEarned) ?: localScore.starsEarned
                                            val done = if (stars > 0) "Giỏi lắm, con được +$stars ⭐! " else "Giỏi lắm! "
                                            watchOrTimeout(
                                                active,
                                                resp?.optInt("granted_seconds", 0) ?: offlineGrantSec(active),
                                                timeoutNotice = done + "Nhưng hôm nay con đã xem hết giờ rồi."
                                            )
                                            KidTvGuardService.instance?.refreshBootstrapFromServer()
                                        }
                                    }
                                }
                            )
                        }
                    }

                    TvMode.QUIZ_SUMMARY -> {
                        val active = ui.activeProfile ?: ui.profiles.firstOrNull()
                        val summary = ui.lastQuizSummary
                        if (active != null && summary != null) {
                            QuizSummaryScreen(
                                profile = active,
                                summary = summary,
                                rewards = ui.rewards,
                                onOpenStore = {
                                    storeNotice = null
                                    GuardStateHolder.update { it.copy(mode = TvMode.REWARD_STORE) }
                                },
                                onPracticeAgain = {
                                    lifecycleScope.launch {
                                        openQuiz(active, earnBonus = false, studyOnly = true, subjectId = quizSubjectId)
                                    }
                                },
                                onBackHome = {
                                    GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                                }
                            )
                        }
                    }

                    TvMode.REWARD_STORE -> {
                        val active = ui.activeProfile ?: ui.profiles.firstOrNull()
                        if (active != null) {
                            RewardStoreScreen(
                                profile = active,
                                rewards = ui.rewards,
                                redemptions = ui.redemptions,
                                serverBaseUrl = ui.serverUrl,
                                tvToken = ui.tvToken,
                                noticeMessage = storeNotice,
                                onRedeem = { item -> handleRedeemRewardItem(active, item) },
                                onStartEarnQuiz = {
                                    lifecycleScope.launch {
                                        openQuiz(active, earnBonus = false, studyOnly = true)
                                    }
                                },
                                onBack = {
                                    storeNotice = null
                                    GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                                }
                            )
                        }
                    }

                    TvMode.TIMEOUT, TvMode.BEDTIME -> TimeoutScreen(
                        isBedtime = ui.mode == TvMode.BEDTIME,
                        bedtimeLabel = ui.bedtimeLabel,
                        standbyCountdownSec = ui.standbyCountdownSec,
                        hdmiCecEnabled = ui.settings.hdmiCecEnabled,
                        allowEarnByQuiz = ui.activeProfile?.allowEarnByQuiz ?: true,
                        stars = ui.activeProfile?.stars ?: 0,
                        starRewardTarget = ui.activeProfile?.starRewardTarget ?: 50,
                        starRewardMin = ui.activeProfile?.starRewardMin ?: 15,
                        overtimeStatus = ui.overtime,
                        onEarnMoreByQuiz = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            lifecycleScope.launch { openQuiz(active, earnBonus = true) }
                        },
                        onRedeemStars = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            if (redeemingStars) return@TimeoutScreen
                            redeemingStars = true
                            lifecycleScope.launch {
                                runCatching { api.redeemStars(active.id) }
                                    .onSuccess { resp ->
                                        val grantedSec = resp.optInt("granted_seconds", 0)
                                        if (grantedSec > 0) KidTvGuardService.playUnlock()
                                        KidTvGuardService.instance?.refreshBootstrapFromServer()
                                        watchOrTimeout(active, grantedSec)
                                    }
                                    .onFailure { err ->
                                        GuardStateHolder.update {
                                            it.copy(
                                                overtime = OvertimeStatus(
                                                    state = "error",
                                                    detail = err.message ?: "Không đổi được sao thưởng."
                                                )
                                            )
                                        }
                                    }
                                redeemingStars = false
                            }
                        },
                        onOpenRewardStore = {
                            storeNotice = null
                            GuardStateHolder.update { it.copy(mode = TvMode.REWARD_STORE) }
                        },
                        onSendOvertimeRequest = { mins, reason ->
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            GuardStateHolder.update {
                                it.copy(
                                    overtime = OvertimeStatus(
                                        state = "waiting",
                                        requestedMinutes = mins,
                                        reason = reason
                                    )
                                )
                            }
                            lifecycleScope.launch {
                                // Only touch the screen that is still waiting: the child may have left it,
                                // or the decision may already be in.
                                runCatching { api.requestOvertime(active.id, mins, reason) }
                                    .onSuccess { resp ->
                                        GuardStateHolder.update {
                                            if (it.overtime.state != "waiting") it
                                            else it.copy(overtime = it.overtime.copy(requestId = resp.optString("id")))
                                        }
                                    }
                                    .onFailure { err ->
                                        GuardStateHolder.update {
                                            if (it.overtime.state != "waiting") it
                                            else it.copy(
                                                overtime = OvertimeStatus(
                                                    state = "error",
                                                    detail = err.message ?: "Không gửi được yêu cầu."
                                                )
                                            )
                                        }
                                    }
                            }
                        },
                        onResumeApproved = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            KidTvGuardService.instance?.startWatching(active.id, ui.sessionRemainingSec)
                        },
                        onBackToLock = {
                            GuardStateHolder.update { SessionRules.toLock(it) }
                        }
                    )

                    TvMode.LICENSE_SOFT -> LicenseSoftScreen(
                        license = ui.license,
                        online = ui.online,
                        parentPinLength = ui.settings.parentPinLength,
                        checking = checkingLicense,
                        onRetry = {
                            if (!checkingLicense) {
                                checkingLicense = true
                                lifecycleScope.launch {
                                    KidTvGuardService.instance?.refreshBootstrapFromServer()
                                    checkingLicense = false
                                }
                            }
                        },
                        onEnterAdultMode = { KidTvGuardService.instance?.enterAdultMode() },
                        onOpenHomeLauncher = { KidTvGuardService.instance?.continueWatching() },
                        onVerifyParentPin = { pin, onResult -> verifyParentPinAsync(pin, onResult) }
                    )

                    TvMode.WATCH -> WatchingScreen(
                        childName = ui.activeProfile?.name ?: "Con",
                        sessionRemainingSec = ui.sessionRemainingSec,
                        needsQuizNextTime = ui.activeProfile?.let {
                            it.requireQuizToUnlock && it.unlockMode != "daily"
                        } ?: true,
                        onContinue = { KidTvGuardService.instance?.continueWatching() },
                        onStop = { KidTvGuardService.instance?.stopWatching() }
                    )

                    else -> if (!ui.isTvDevice) {
                        PhoneKidScreen(
                            profiles = ui.profiles,
                            activeProfile = ui.activeProfile ?: ui.profiles.firstOrNull(),
                            subjects = ui.subjects,
                            rewards = ui.rewards,
                            redemptions = ui.redemptions,
                            online = ui.online,
                            studyOnlyMode = ui.phoneStudyOnlyMode,
                            serverBaseUrl = ui.serverUrl,
                            tvToken = ui.tvToken,
                            noticeMessage = storeNotice,
                            onSelectChild = { profile ->
                                storeNotice = null
                                GuardStateHolder.update { it.copy(activeChildId = profile.id) }
                            },
                            onStartStudyQuiz = { profile, subjectId ->
                                storeNotice = null
                                lifecycleScope.launch {
                                    openQuiz(profile, earnBonus = false, studyOnly = true, subjectId = subjectId)
                                }
                            },
                            onOpenWatchTv = { profile -> handleWatchFlow(profile) },
                            onRedeemReward = { profile, item -> handleRedeemRewardItem(profile, item) },
                            onToggleStudyOnlyMode = { next ->
                                KidTvGuardService.instance?.setPhoneStudyOnlyMode(next)
                                storeNotice = if (next) "📚 Đã bật chế độ Chỉ học (không khóa app)." else "🔒 Đã bật chế độ Khóa app giải trí."
                            },
                            onVerifyParentPin = { pin, cb ->
                                verifyParentPinAsync(pin) { ok, _, err -> cb(ok, err) }
                            }
                        )
                    } else LockHomeScreen(
                        profiles = ui.profiles,
                        online = ui.online,
                        parentPinLength = ui.settings.parentPinLength,
                        serverBaseUrl = ui.serverUrl,
                        tvToken = ui.tvToken,
                        availableUpdate = ui.availableUpdate,
                        updateProgress = ui.updateProgress,
                        onStartUpdate = { KidTvGuardService.instance?.downloadAndInstallUpdate() },
                        onEnterAdultMode = { KidTvGuardService.instance?.enterAdultMode() },
                        onSelectProfile = { profile -> handleWatchFlow(profile) },
                        onStartStudyQuiz = { profile ->
                            lifecycleScope.launch {
                                openQuiz(profile, earnBonus = false, studyOnly = true)
                            }
                        },
                        onOpenRewardStore = { profile ->
                            storeNotice = null
                            GuardStateHolder.update { it.copy(activeChildId = profile.id, mode = TvMode.REWARD_STORE) }
                        },
                        onVerifyChildPin = { profile, pin, onResult ->
                            lifecycleScope.launch {
                                try {
                                    val ok = api.verifyPin(pin, childId = profile.id)
                                    onResult(ok, 0, null)
                                } catch (locked: PinLockedException) {
                                    onResult(false, locked.retryAfterSec, locked.message)
                                } catch (_: Exception) {
                                    val ok = when {
                                        profile.childPinHash.startsWith("pbkdf2_sha256$") ->
                                            PinVerifier.verifyPbkdf2Sha256(pin, profile.childPinHash)
                                        profile.childPin.isNotEmpty() -> pin == profile.childPin
                                        else -> false
                                    }
                                    onResult(ok, 0, null)
                                }
                            }
                        },
                        onVerifyParentPin = { pin, onResult -> verifyParentPinAsync(pin, onResult) }
                    )
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (GuardStateHolder.current.mode != TvMode.SETUP) {
            hideSoftKeyboard()
        }
    }

    private fun hideSoftKeyboard() {
        val imm = getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager ?: return
        window.decorView.post {
            imm.hideSoftInputFromWindow(window.decorView.windowToken, 0)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        applyProvisioningExtras(intent)
    }

    private fun applyProvisioningExtras(intent: Intent?) {
        val url = intent?.getStringExtra(EXTRA_SERVER_URL)?.trim()
        val token = intent?.getStringExtra(EXTRA_TV_TOKEN)?.trim()
        if (!url.isNullOrBlank() && !token.isNullOrBlank()) {
            lifecycleScope.launch {
                // This activity is exported: once paired, no other app may switch the server.
                if (store.getTvToken().isNotBlank()) return@launch
                store.saveCredentials(url, token)
                GuardStateHolder.update { it.copy(serverUrl = url, tvToken = token) }
                startService(
                    Intent(this@MainActivity, KidTvGuardService::class.java).apply {
                        action = KidTvGuardService.ACTION_REFRESH
                    }
                )
            }
        }
    }
}
