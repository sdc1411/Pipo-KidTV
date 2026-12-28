package com.pipo.kidtv.guard

import android.content.Context
import android.media.AudioAttributes
import android.media.SoundPool
import com.pipo.kidtv.R

class KidTvSfxPlayer(context: Context) {
    private val pool: SoundPool = SoundPool.Builder()
        .setMaxStreams(4)
        .setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build()
        )
        .build()

    private val idFocus = pool.load(context, R.raw.sfx_focus, 1)
    private val idClick = pool.load(context, R.raw.sfx_click, 1)
    private val idCorrect = pool.load(context, R.raw.sfx_correct, 1)
    private val idWrong = pool.load(context, R.raw.sfx_wrong, 1)
    private val idUnlock = pool.load(context, R.raw.sfx_unlock_fanfare, 1)
    private val idNotify = pool.load(context, R.raw.sfx_notify, 1)
    private val idTimeout = pool.load(context, R.raw.sfx_timeout, 1)

    @Volatile
    private var lastFocusMs = 0L

    private fun isEnabled(): Boolean = GuardStateHolder.current.settings.sfxEnabled

    private fun playRaw(id: Int, volume: Float = 0.85f) {
        if (!isEnabled()) return
        runCatching { pool.play(id, volume, volume, 1, 0, 1.0f) }
    }

    fun playFocus() {
        val now = System.currentTimeMillis()
        if (now - lastFocusMs < 60L) return
        lastFocusMs = now
        playRaw(idFocus, 0.55f)
    }

    fun playClick() = playRaw(idClick, 0.72f)
    fun playCorrect() = playRaw(idCorrect, 0.90f)
    fun playWrong() = playRaw(idWrong, 0.82f)
    fun playUnlock() = playRaw(idUnlock, 0.92f)
    fun playNotify() = playRaw(idNotify, 0.88f)
    fun playTimeout() = playRaw(idTimeout, 0.86f)

    fun release() {
        runCatching { pool.release() }
    }
}
