package com.pipo.kidtv.data

import android.content.Context
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.first

private val Context.kidTvDataStore by preferencesDataStore(name = "pipo_kidtv_prefs")

class LocalStore(private val context: Context) {
    companion object {
        const val DEFAULT_SERVER_URL = "http://192.168.1.22:8091"
        private val KEY_SERVER_URL = stringPreferencesKey("server_url")
        private val KEY_TV_TOKEN = stringPreferencesKey("tv_token")
        private val KEY_BOOTSTRAP_JSON = stringPreferencesKey("bootstrap_json")
        private val KEY_ACTIVE_CHILD = stringPreferencesKey("active_child_id")
        private val KEY_USAGE_LEDGER = stringPreferencesKey("usage_ledger")
        private val KEY_SESSION_REM_SEC = intPreferencesKey("session_remaining_sec")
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

    suspend fun saveSessionState(childId: String?, remainingSec: Int) {
        context.kidTvDataStore.edit {
            it[KEY_ACTIVE_CHILD] = childId ?: ""
            it[KEY_SESSION_REM_SEC] = remainingSec
        }
    }

    suspend fun getActiveChildId(): String? =
        context.kidTvDataStore.data.first()[KEY_ACTIVE_CHILD]?.ifBlank { null }

    suspend fun getSessionRemainingSec(): Int =
        context.kidTvDataStore.data.first()[KEY_SESSION_REM_SEC] ?: 0
}
