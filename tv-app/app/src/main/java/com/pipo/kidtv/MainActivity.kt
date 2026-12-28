package com.pipo.kidtv

import android.content.Context
import android.content.Intent
import android.os.Bundle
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
import com.pipo.kidtv.data.KidTvApi
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.PinVerifier
import com.pipo.kidtv.data.QuizQuestion
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.guard.GuardStateHolder
import com.pipo.kidtv.guard.KidTvGuardService
import com.pipo.kidtv.guard.ScheduleEvaluator
import com.pipo.kidtv.ui.screens.LockHomeScreen
import java.util.Calendar
import com.pipo.kidtv.ui.screens.QuizGateScreen
import com.pipo.kidtv.ui.screens.SetupScreen
import com.pipo.kidtv.ui.screens.TimeoutScreen
import com.pipo.kidtv.ui.theme.PipoKidTvTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    companion object {
        const val EXTRA_SERVER_URL = "server_url"
        const val EXTRA_TV_TOKEN = "tv_token"
    }

    private lateinit var store: LocalStore
    private lateinit var api: KidTvApi

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        store = LocalStore(this)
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
                    if (m == TvMode.QUIZ) {
                        GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                    }
                    // LOCK, TIMEOUT, BEDTIME deliberately ignore Back
                }
            }
        )

        applyProvisioningExtras(intent)
        KidTvGuardService.start(this)

        setContent {
            PipoKidTvTheme {
                val ui by GuardStateHolder.state.collectAsState()
                var setupError by remember { mutableStateOf<String?>(null) }
                var quizQuestions by remember { mutableStateOf<List<QuizQuestion>>(emptyList()) }
                var quizSessionKey by remember { mutableIntStateOf(0) }

                LaunchedEffect(ui.mode) {
                    if (ui.mode != TvMode.SETUP) {
                        hideSoftKeyboard()
                    }
                }

                fun initialQuizFetchCount(questionsToUnlock: Int): Int =
                    (questionsToUnlock * 3).coerceIn(15, 30)

                when (ui.mode) {
                    TvMode.SETUP -> SetupScreen(
                        initialUrl = ui.serverUrl,
                        initialToken = ui.tvToken,
                        errorMessage = setupError,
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
                                autoReadQuestions = ui.settings.ttsReadQuestions,
                                onSpeakEnglish = { text -> KidTvGuardService.instance?.speakEnglish(text) },
                                onSpeakVietnamese = { text -> KidTvGuardService.instance?.speakVietnamese(text) },
                                onNeedMoreQuestions = { excludeIds ->
                                    runCatching {
                                        api.startQuiz(active.id, 15, excludeIds)
                                    }.getOrDefault(emptyList())
                                },
                                onBack = {
                                    KidTvGuardService.instance?.stopSpeaking()
                                    GuardStateHolder.update { it.copy(mode = TvMode.LOCK) }
                                },
                                onComplete = { results ->
                                    KidTvGuardService.instance?.speakVietnamese("Xuất sắc! Chúc ${active.name} xem tivi vui vẻ nhé!")
                                    lifecycleScope.launch {
                                        val grantedSec = runCatching {
                                            val resp = api.completeQuiz(active.id, results)
                                            resp.optInt("granted_seconds", active.sessionDurationMin * 60)
                                        }.getOrDefault(active.sessionDurationMin * 60)
                                        KidTvGuardService.instance?.startWatching(active.id, grantedSec)
                                    }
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
                        overtimeStatus = ui.overtime,
                        onEarnMoreByQuiz = {
                            val active = ui.activeProfile ?: return@TimeoutScreen
                            lifecycleScope.launch {
                                quizQuestions = runCatching {
                                    api.startQuiz(active.id, initialQuizFetchCount(active.questionsToUnlock))
                                }.getOrDefault(GuardStateHolder.offlineQuestionsMap[active.id].orEmpty())
                                quizSessionKey += 1
                                GuardStateHolder.update { it.copy(mode = TvMode.QUIZ) }
                            }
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
                                runCatching { api.requestOvertime(active.id, mins, reason) }
                                    .onFailure { err ->
                                        GuardStateHolder.update {
                                            it.copy(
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
                            GuardStateHolder.update {
                                it.copy(mode = TvMode.LOCK, overtime = OvertimeStatus())
                            }
                        }
                    )

                    else -> LockHomeScreen(
                        profiles = ui.profiles,
                        online = ui.online,
                        onSelectProfile = { profile ->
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
                                GuardStateHolder.update {
                                    it.copy(
                                        mode = TvMode.BEDTIME,
                                        bedtimeLabel = bedtime.label,
                                        standbyCountdownSec = it.settings.standbySec
                                    )
                                }
                                return@LockHomeScreen
                            }
                            if (!profile.requireQuizToUnlock) {
                                if (profile.todayRemainingMin <= 0) {
                                    KidTvGuardService.playTimeout()
                                    GuardStateHolder.update {
                                        it.copy(
                                            mode = TvMode.TIMEOUT,
                                            standbyCountdownSec = it.settings.standbySec,
                                            overtime = OvertimeStatus(state = "idle")
                                        )
                                    }
                                    return@LockHomeScreen
                                }
                                lifecycleScope.launch {
                                    val fallbackSec = minOf(profile.sessionDurationMin, profile.todayRemainingMin) * 60
                                    val grantedSec = runCatching {
                                        val resp = api.unlockDirect(profile.id)
                                        resp.optInt("granted_seconds", fallbackSec)
                                    }.getOrDefault(fallbackSec)
                                    if (grantedSec <= 0) {
                                        KidTvGuardService.playTimeout()
                                        GuardStateHolder.update {
                                            it.copy(
                                                mode = TvMode.TIMEOUT,
                                                standbyCountdownSec = it.settings.standbySec,
                                                overtime = OvertimeStatus(state = "idle")
                                            )
                                        }
                                    } else {
                                        KidTvGuardService.playUnlock()
                                        KidTvGuardService.instance?.speakVietnamese("Chúc ${profile.name} xem tivi vui vẻ nhé!")
                                        KidTvGuardService.instance?.startWatching(profile.id, grantedSec)
                                    }
                                }
                            } else {
                                lifecycleScope.launch {
                                    val loaded = runCatching {
                                        api.startQuiz(profile.id, initialQuizFetchCount(profile.questionsToUnlock))
                                    }.getOrDefault(GuardStateHolder.offlineQuestionsMap[profile.id].orEmpty())
                                    quizQuestions = loaded
                                    quizSessionKey += 1
                                    GuardStateHolder.update { it.copy(mode = TvMode.QUIZ) }
                                }
                            }
                        },
                        onVerifyParentPin = { pin, onResult ->
                            lifecycleScope.launch {
                                val ok = runCatching { api.verifyPin(pin) }
                                    .getOrElse {
                                        PinVerifier.verifyPbkdf2Sha256(pin, ui.settings.parentPinHash)
                                    }
                                onResult(ok)
                                if (ok) {
                                    KidTvGuardService.instance?.enterAdultMode()
                                }
                            }
                        }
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
