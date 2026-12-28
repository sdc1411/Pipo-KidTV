package com.pipo.kidtv.guard

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

class TvTtsSpeaker(context: Context) : TextToSpeech.OnInitListener {
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext, this)
    @Volatile
    private var ready = false

    companion object {
        // ":" is a division sign only between two operands ("24 : 6", "x : 3", "(8+4):2").
        // In "Câu 1: 5 quả táo" or "Tìm x: ..." it is punctuation.
        private val SPACED_DIVISION = Regex("(?<=[0-9)²]|\\b[a-zA-Z])\\s+:\\s+(?=[0-9(√?]|[a-zA-Z]\\b)")
        private val TIGHT_COLON = Regex("([0-9]+|\\)):([0-9]+|\\()")

        private fun isClockTime(left: String, right: String): Boolean =
            right.length == 2 && (left.toIntOrNull() ?: 99) <= 23 && (right.toIntOrNull() ?: 99) <= 59

        fun formatVietnameseForTts(text: String): String {
            return text
                .replace("×", " nhân ")
                .replace(SPACED_DIVISION, " chia ")
                .replace(TIGHT_COLON) { m ->
                    val (left, right) = m.destructured
                    if (isClockTime(left, right)) m.value else "$left chia $right"
                }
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
