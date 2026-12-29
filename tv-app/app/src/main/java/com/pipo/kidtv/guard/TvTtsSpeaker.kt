package com.pipo.kidtv.guard

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

class TvTtsSpeaker(context: Context) : TextToSpeech.OnInitListener {
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext, this)
    @Volatile
    private var ready = false

    companion object {
        // The TV's own voice reads every ":" as "chia" (divided by), so none may reach it.
        // ":" is a division sign only between two operands ("24 : 6", "x : 3", "42 : ☐", "(8+4):2").
        // In "Câu 1: 5 quả táo" or "640 là:" it is punctuation.
        private const val LEFT = "(?<=[0-9)²?☐⬚])"
        private const val RIGHT = "(?=[0-9(√?☐⬚])"
        private val SPACED_DIVISION =
            Regex("(?<=[0-9)²?☐⬚]|\\b[a-zA-Z])\\s+:\\s+(?=[0-9(√?☐⬚]|[a-zA-Z]\\b)")
        private val TIGHT_COLON = Regex("([0-9]+|\\)):([0-9]+|\\()")
        private val COLON = Regex("\\s*:")
        private val TIMES = Regex("$LEFT\\s*[xX*]\\s*$RIGHT")
        private val SPACED_MINUS = Regex("$LEFT\\s+[-–]\\s+$RIGHT")
        private val TIGHT_MINUS = Regex("(?<=[0-9)])[-–](?=[0-9(])")
        private val GREATER = Regex("$LEFT\\s*>\\s*$RIGHT")
        private val LESS = Regex("$LEFT\\s*<\\s*$RIGHT")
        // "6 - 8 tuổi" is a range, "Giá trị của biểu thức 86 - 8" is not.
        private val CALCULATION =
            Regex("[=+×−÷]|phép|biểu thức|kết quả|đặt tính|\\btính\\b", RegexOption.IGNORE_CASE)
        // The "?" that stands for the missing number, unlike the one that ends a question.
        private val UNKNOWN = Regex("\\?(?=\\s*(?:[+×−÷=]|(?:nhân|chia|trừ|lớn hơn|bé hơn)\\s))")
        // Dots to fill in become one mark (⬚) first, so that they count as an operand.
        private val DOTTED_BLANK = Regex("(?:…\\s*){2,}|\\.{4,}|…(?=\\s*[+×−÷=])")

        private fun clockTime(left: String, right: String): String? {
            if (right.length != 2 || (left.toIntOrNull() ?: 99) > 23 || (right.toIntOrNull() ?: 99) > 59) return null
            return if (right == "00") "$left giờ" else "$left giờ $right"
        }

        fun formatVietnameseForTts(text: String): String {
            val isCalculation = CALCULATION.containsMatchIn(text)
            var s = text
                .replace("□", "☐")
                .replace(DOTTED_BLANK, "⬚ ")
                .replace(SPACED_DIVISION, " chia ")
                .replace(TIGHT_COLON) { m ->
                    val (left, right) = m.destructured
                    clockTime(left, right) ?: "$left chia $right"
                }
                .replace(COLON, ",")
                .replace(TIMES, " nhân ")
                .replace(GREATER, " lớn hơn ")
                .replace(LESS, " bé hơn ")
            if (isCalculation) s = s.replace(SPACED_MINUS, " trừ ").replace(TIGHT_MINUS, " trừ ")
            return s
                .replace(UNKNOWN, " hỏi chấm ")
                .replace("?", "")
                .replace("⬚", " chấm chấm ")
                .replace("☐", " ô trống ")
                .replace(Regex("[×·]"), " nhân ")
                .replace("÷", " chia ")
                .replace("−", " trừ ")
                .replace("+", " cộng ")
                .replace("=", " bằng ")
                .replace("²", " bình phương")
                .replace("√", " căn bậc hai của ")
                .replace(Regex("\\s+"), " ")
                .replace(Regex("\\s+(?=[,.)])"), "")
                .trim(' ', ',')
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

    fun speakEnglish(text: String, slow: Boolean = false) {
        if (!ready || text.isBlank()) return
        tts.language = Locale.US
        tts.setSpeechRate(if (slow) 0.65f else 0.88f)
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
