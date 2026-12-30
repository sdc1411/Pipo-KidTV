package com.pipo.kidtv.data

import android.content.Context
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first

private val Context.kidTvDataStore by preferencesDataStore(name = "pipo_kidtv_prefs")

class LocalStore(private val context: Context) {
    companion object {
        // LAN devices can still enter a local IP manually (e.g. http://192.168.1.22:8091).
        const val DEFAULT_SERVER_URL = "https://kidtv.pipotools.io.vn"
        private val KEY_SERVER_URL = stringPreferencesKey("server_url")
        private val KEY_TV_TOKEN = stringPreferencesKey("tv_token")
        private val KEY_BOOTSTRAP_JSON = stringPreferencesKey("bootstrap_json")
        private val KEY_ACTIVE_CHILD = stringPreferencesKey("active_child_id")
        private val KEY_USAGE_LEDGER = stringPreferencesKey("usage_ledger")
        private val KEY_SESSION_REM_SEC = intPreferencesKey("session_remaining_sec")
        private val KEY_SESSION_SAVED_AT_MS = longPreferencesKey("session_saved_at_ms")
        private val KEY_PHONE_STUDY_ONLY = booleanPreferencesKey("phone_study_only_mode")
        private val KEY_PIN_FAILS = intPreferencesKey("offline_pin_fails")
        private val KEY_PIN_LOCK_SEC = intPreferencesKey("offline_pin_lock_sec")
        private val KEY_PIN_LOCKED_AT = longPreferencesKey("offline_pin_locked_at_elapsed_ms")
        private val KEY_PENDING_QUIZZES = stringPreferencesKey("pending_quizzes_json")
    }

    suspend fun getServerUrl(): String =
        context.kidTvDataStore.data.first()[KEY_SERVER_URL] ?: DEFAULT_SERVER_URL

    suspend fun getTvToken(): String =
        context.kidTvDataStore.data.first()[KEY_TV_TOKEN] ?: ""

    suspend fun saveCredentials(serverUrl: String, tvToken: String) {
        val clean = serverUrl.trim().trimEnd('/')
        context.kidTvDataStore.edit {
            it[KEY_SERVER_URL] = clean
            it[KEY_TV_TOKEN] = tvToken.trim()
        }
    }

    suspend fun saveBootstrapJson(raw: String) {
        context.kidTvDataStore.edit { it[KEY_BOOTSTRAP_JSON] = raw }
    }

    suspend fun getBootstrapJson(): String? =
        context.kidTvDataStore.data.first()[KEY_BOOTSTRAP_JSON]

    suspend fun saveUsageLedger(encoded: String) {
        context.kidTvDataStore.edit { it[KEY_USAGE_LEDGER] = encoded }
    }

    suspend fun getUsageLedger(): String =
        context.kidTvDataStore.data.first()[KEY_USAGE_LEDGER] ?: ""

    suspend fun saveSessionState(
        childId: String?,
        remainingSec: Int,
        savedAtMs: Long = System.currentTimeMillis()
    ) {
        context.kidTvDataStore.edit {
            it[KEY_ACTIVE_CHILD] = childId ?: ""
            it[KEY_SESSION_REM_SEC] = remainingSec
            it[KEY_SESSION_SAVED_AT_MS] = savedAtMs
        }
    }

    suspend fun getActiveChildId(): String? =
        context.kidTvDataStore.data.first()[KEY_ACTIVE_CHILD]?.ifBlank { null }

    suspend fun getSessionRemainingSec(): Int =
        context.kidTvDataStore.data.first()[KEY_SESSION_REM_SEC] ?: 0

    suspend fun getSessionSavedAtMs(): Long =
        context.kidTvDataStore.data.first()[KEY_SESSION_SAVED_AT_MS] ?: 0L

    suspend fun getPhoneStudyOnlyMode(): Boolean =
        context.kidTvDataStore.data.first()[KEY_PHONE_STUDY_ONLY] ?: true

    suspend fun setPhoneStudyOnlyMode(studyOnly: Boolean) {
        context.kidTvDataStore.edit { it[KEY_PHONE_STUDY_ONLY] = studyOnly }
    }

    suspend fun getPinAttemptState(): PinAttemptState {
        val prefs = context.kidTvDataStore.data.first()
        return PinAttemptState(
            fails = prefs[KEY_PIN_FAILS] ?: 0,
            lockSec = prefs[KEY_PIN_LOCK_SEC] ?: 0,
            lockedAtElapsedMs = prefs[KEY_PIN_LOCKED_AT] ?: 0L
        )
    }

    suspend fun savePinAttemptState(state: PinAttemptState) {
        context.kidTvDataStore.edit {
            it[KEY_PIN_FAILS] = state.fails
            it[KEY_PIN_LOCK_SEC] = state.lockSec
            it[KEY_PIN_LOCKED_AT] = state.lockedAtElapsedMs
        }
    }

    suspend fun getPendingQuizzesJson(): String =
        context.kidTvDataStore.data.first()[KEY_PENDING_QUIZZES] ?: ""

    suspend fun savePendingQuizzesJson(raw: String) {
        context.kidTvDataStore.edit { it[KEY_PENDING_QUIZZES] = raw }
    }
}
