package com.pipo.kidtv.guard

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

class TvTtsSpeaker(context: Context) : TextToSpeech.OnInitListener {
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext, this)
    @Volatile
    private var ready = false

    companion object {
        fun formatVietnameseForTts(text: String): String {
            return text
                .replace("×", " nhân ")
                .replace(":", " chia ")
                .replace("−", " trừ ")
                .replace("+", " cộng ")
                .replace("=", " bằng ")
                .replace("²", " bình phương")
                .replace("√", " căn bậc hai của ")
                .replace("?", "")
                .replace(Regex("\\s+"), " ")
                .trim()
        }
    }

    override fun onInit(status: Int) {
        ready = (status == TextToSpeech.SUCCESS)
    }

    fun speakVietnamese(text: String) {
        if (!ready || text.isBlank()) return
        val spoken = formatVietnameseForTts(text)
        tts.language = Locale("vi", "VN")
        tts.setSpeechRate(0.95f)
        tts.speak(spoken, TextToSpeech.QUEUE_FLUSH, null, "pipo_vi_${System.currentTimeMillis()}")
    }

    fun speakEnglish(text: String) {
        if (!ready || text.isBlank()) return
        tts.language = Locale.US
        tts.setSpeechRate(0.88f)
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "pipo_en_${System.currentTimeMillis()}")
    }

    fun stop() {
        runCatching { tts.stop() }
    }

    fun shutdown() {
        runCatching { tts.stop() }
        runCatching { tts.shutdown() }
    }
}
