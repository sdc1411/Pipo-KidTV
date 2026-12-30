package com.pipo.kidtv.guard

import com.pipo.kidtv.data.AppUpdateInfo
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.data.OvertimeStatus
import com.pipo.kidtv.data.QuizSummaryData
import com.pipo.kidtv.data.RewardItem
import com.pipo.kidtv.data.RewardRedemption
import com.pipo.kidtv.data.TvLicenseInfo
import com.pipo.kidtv.data.TvMode
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.data.TvSettings
import com.pipo.kidtv.data.TvSubject
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

data class GuardUiState(
    val mode: TvMode = TvMode.SETUP,
    val serverUrl: String = LocalStore.DEFAULT_SERVER_URL,
    val tvToken: String = "",
    val online: Boolean = false,
    val license: TvLicenseInfo = TvLicenseInfo(),
    val profiles: List<TvProfile> = emptyList(),
    val subjects: List<TvSubject> = emptyList(),
    val rewards: List<RewardItem> = emptyList(),
    val redemptions: List<RewardRedemption> = emptyList(),
    val settings: TvSettings = TvSettings(),
    val isTvDevice: Boolean = true,
    val phoneStudyOnlyMode: Boolean = true,
    val lastQuizSummary: QuizSummaryData? = null,
    val activeChildId: String? = null,
    val sessionRemainingSec: Int = 0,
    val adultMode: Boolean = false,
    val adultExpiresAtMs: Long = 0L,
    val activeAppPackage: String? = null,
    val activeAppLabel: String = "Đang chờ",
    val bedtimeLabel: String = "",
    val standbyCountdownSec: Int = 60,
    val overtime: OvertimeStatus = OvertimeStatus(),
    val statusBanner: String? = null,
    val availableUpdate: AppUpdateInfo? = null,
    val updateProgress: String? = null
) {
    val activeProfile: TvProfile?
        get() = profiles.firstOrNull { it.id == activeChildId }
}

object GuardStateHolder {
    private val _state = MutableStateFlow(GuardUiState())
    val state: StateFlow<GuardUiState> = _state.asStateFlow()

    var offlineQuestionsMap: Map<String, List<com.pipo.kidtv.data.QuizQuestion>> = emptyMap()

    fun update(transform: (GuardUiState) -> GuardUiState) {
        _state.update(transform)
    }

    val current: GuardUiState
        get() = _state.value
}
