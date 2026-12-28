package com.pipo.kidtv.ui.screens

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.QuestionImageLoader
import com.pipo.kidtv.data.QuizQuestion
import com.pipo.kidtv.data.QuizResultItem
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.data.TvSubject
import com.pipo.kidtv.guard.KidTvGuardService
import com.pipo.kidtv.ui.components.DpadFocusableCard
import com.pipo.kidtv.ui.theme.PipoBlue
import com.pipo.kidtv.ui.theme.PipoGreen
import com.pipo.kidtv.ui.theme.PipoOrange
import com.pipo.kidtv.ui.theme.PipoPastelCream
import com.pipo.kidtv.ui.theme.PipoPastelPink
import com.pipo.kidtv.ui.theme.PipoPastelSky
import com.pipo.kidtv.ui.theme.PipoPink
import com.pipo.kidtv.ui.theme.PipoTextMain
import com.pipo.kidtv.ui.theme.PipoTextMuted
import com.pipo.kidtv.ui.theme.parseColorSafe
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun QuizGateScreen(
    profile: TvProfile,
    subjects: List<TvSubject>,
    questions: List<QuizQuestion>,
    sessionKey: Int = 0,
    serverBaseUrl: String = "",
    autoReadQuestions: Boolean = true,
    onSpeakEnglish: (String) -> Unit,
    onSpeakVietnamese: (String) -> Unit = {},
    onNeedMoreQuestions: suspend (excludeIds: List<String>) -> List<QuizQuestion> = { emptyList() },
    onBack: () -> Unit,
    onComplete: (List<QuizResultItem>) -> Unit
) {
    if (questions.isEmpty()) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink))),
            contentAlignment = Alignment.Center
        ) {
            Text(
                "Đang chuẩn bị bài tập cho ${profile.name}...",
                fontSize = 22.sp,
                fontWeight = FontWeight.Bold,
                color = PipoTextMain
            )
        }
        return
    }

    val scope = rememberCoroutineScope()
    val questionQueue = remember(profile.id, sessionKey) {
        mutableStateListOf<QuizQuestion>().apply { addAll(questions) }
    }
    var queueIndex by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var currentQuestion by remember(profile.id, sessionKey) { mutableStateOf(questions.first()) }
    var stepCounter by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var correctCount by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var goal by remember(profile.id, sessionKey) { mutableIntStateOf(profile.questionsToUnlock.coerceAtLeast(1)) }
    var selectedOpt by remember(profile.id, sessionKey) { mutableStateOf<Int?>(null) }
    // Pressing OK twice on "Mở khóa TV!" must not submit the quiz (and earn its stars) twice.
    var submitted by remember(profile.id, sessionKey) { mutableStateOf(false) }
    var lockRemainingSec by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var loadingMore by remember(profile.id, sessionKey) { mutableStateOf(false) }
    val results = remember(profile.id, sessionKey) { mutableStateListOf<QuizResultItem>() }
    val answeredCorrectIds = remember(profile.id, sessionKey) { mutableSetOf<String>() }
    val wrongPool = remember(profile.id, sessionKey) { mutableStateListOf<QuizQuestion>() }
    val seenIds = remember(profile.id, sessionKey) { mutableSetOf<String>().apply { add(questions.first().id) } }

    val optionAFocus = remember { FocusRequester() }
    val nextBtnFocus = remember { FocusRequester() }

    val q = currentQuestion
    val subject = subjects.firstOrNull { it.id == q.subjectId }
    val subColor = parseColorSafe(subject?.colorHex ?: "#E41E66", PipoPink)
    val subBg = parseColorSafe(subject?.bgHex ?: "#FCE7F3", Color(0xFFFCE7F3))
    val questionBitmap by produceState<Bitmap?>(
        initialValue = null,
        key1 = q.imageUrl,
        key2 = serverBaseUrl
    ) {
        value = QuestionImageLoader.load(serverBaseUrl, q.imageUrl)
    }

    fun fetchMoreIfNeeded() {
        val remainingUnseen = (queueIndex + 1 until questionQueue.size)
            .count { questionQueue[it].id !in answeredCorrectIds }
        if (remainingUnseen <= 2 && !loadingMore) {
            loadingMore = true
            val excludeSnapshot = (seenIds + questionQueue.map { it.id }).toList()
            scope.launch {
                val extra = runCatching { onNeedMoreQuestions(excludeSnapshot) }.getOrDefault(emptyList())
                val existingIds = questionQueue.map { it.id }.toSet()
                val existingPrompts = questionQueue.map { it.prompt }.toSet()
                extra.forEach { item ->
                    if (item.id !in existingIds && item.id !in answeredCorrectIds && item.prompt !in existingPrompts) {
                        questionQueue.add(item)
                    }
                }
                loadingMore = false
            }
        }
    }

    fun advanceToNextQuestion() {
        // 1. Prefer unseen questions in queue that were not answered correctly yet
        var foundIdx = -1
        for (i in (queueIndex + 1) until questionQueue.size) {
            if (questionQueue[i].id !in answeredCorrectIds) {
                foundIdx = i
                break
            }
        }
        if (foundIdx >= 0) {
            queueIndex = foundIdx
            currentQuestion = questionQueue[foundIdx]
        } else if (wrongPool.isNotEmpty()) {
            // 2. If queue exhausted, review only questions the child got wrong earlier
            val nextWrong = wrongPool.removeAt(0)
            currentQuestion = nextWrong
        } else {
            // 3. Last-resort fallback when the entire DB bank is smaller than the session goal
            val nextIdx = (queueIndex + 1) % questionQueue.size
            queueIndex = nextIdx
            currentQuestion = questionQueue[nextIdx]
        }
        seenIds.add(currentQuestion.id)
        selectedOpt = null
        stepCounter += 1
        fetchMoreIfNeeded()
    }

    LaunchedEffect(stepCounter) {
        withFrameNanos {}
        delay(80L)
        runCatching { optionAFocus.requestFocus() }
        fetchMoreIfNeeded()
        if (!q.ttsText.isNullOrBlank()) {
            delay(200L)
            onSpeakEnglish(q.ttsText)
        } else if (autoReadQuestions) {
            delay(200L)
            onSpeakVietnamese(q.prompt)
        }
    }

    LaunchedEffect(selectedOpt, lockRemainingSec) {
        if (selectedOpt != null && lockRemainingSec == 0) {
            withFrameNanos {}
            delay(60L)
            runCatching { nextBtnFocus.requestFocus() }
        }
    }

    LaunchedEffect(lockRemainingSec) {
        if (lockRemainingSec > 0) {
            delay(1000)
            lockRemainingSec -= 1
        }
    }

    val letters = listOf("A", "B", "C", "D")
    val optionBgs = listOf(Color(0xFFFFF1F2), Color(0xFFF0F9FF), Color(0xFFF0FDF4), Color(0xFFFFF7ED))
    val optionBorders = listOf(Color(0xFFFECDD3), Color(0xFFBAE6FD), Color(0xFFBBF7D0), Color(0xFFFED7AA))
    val optionBadges = listOf(PipoPink, PipoBlue, PipoGreen, PipoOrange)

    // Adaptive typography to prevent vertical or horizontal clipping on 960x540dp TV screen
    val promptLen = q.prompt.length
    val maxOptLen = q.options.maxOfOrNull { it.length } ?: 0
    val optFontSize = when {
        maxOptLen <= 28 -> 18.sp
        maxOptLen <= 52 -> 15.5.sp
        else -> 13.5.sp
    }
    val optLineHeight = when {
        maxOptLen <= 28 -> 23.sp
        maxOptLen <= 52 -> 20.sp
        else -> 18.sp
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(horizontal = 36.dp, vertical = 18.dp)
    ) {
        Column(
            modifier = Modifier.fillMaxSize(),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            // 1. Top bar
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(
                    modifier = Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    DpadFocusableCard(onClick = onBack, cornerRadius = 999.dp) {
                        Text(
                            "← Đổi bé",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold,
                            color = PipoTextMuted,
                            maxLines = 1,
                            softWrap = false,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp)
                        )
                    }
                    Surface(shape = CircleShape, color = subBg) {
                        Text(
                            "${subject?.icon ?: "📘"} ${subject?.name ?: q.subjectId} • ${q.gradeGroup}",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = subColor,
                            maxLines = 1,
                            softWrap = false,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp)
                        )
                    }
                    if (q.examPack.isNotBlank()) {
                        Surface(shape = CircleShape, color = Color(0xFFFFEDD5)) {
                            Text(
                                "📌 ${q.examPack}",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = Color(0xFFC2410C),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier
                                    .widthIn(max = 220.dp)
                                    .padding(horizontal = 12.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
                Text(
                    "Đúng $correctCount/$goal • ⭐ ${profile.stars}",
                    fontSize = 17.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain,
                    maxLines = 1,
                    softWrap = false
                )
            }

            // 2. Progress bar
            val progress = (correctCount.toFloat() / goal.coerceAtLeast(1)).coerceIn(0f, 1f)
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(10.dp)
                    .background(Color.White, CircleShape)
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(progress)
                        .fillMaxHeight()
                        .background(Brush.horizontalGradient(listOf(PipoPink, PipoOrange, PipoGreen)), CircleShape)
                )
            }

            // 3. Question Card (flexes cleanly inside remaining height so answers & bottom bar never clip)
            Surface(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f, fill = true),
                shape = RoundedCornerShape(24.dp),
                color = Color.White,
                shadowElevation = 6.dp
            ) {
                val bmp = questionBitmap
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    if (bmp != null) {
                        val imgPromptSize = when {
                            promptLen <= 75 -> 21.sp
                            promptLen <= 125 -> 18.sp
                            else -> 16.sp
                        }
                        val imgPromptLine = when {
                            promptLen <= 75 -> 27.sp
                            promptLen <= 125 -> 24.sp
                            else -> 21.sp
                        }
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 22.dp, vertical = 14.dp),
                            horizontalArrangement = Arrangement.spacedBy(20.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Image(
                                bitmap = bmp.asImageBitmap(),
                                contentDescription = "Hình minh họa câu hỏi",
                                contentScale = ContentScale.Fit,
                                modifier = Modifier
                                    .widthIn(max = 230.dp)
                                    .heightIn(max = 128.dp)
                                    .clip(RoundedCornerShape(14.dp))
                                    .background(Color(0xFFF8FAFC))
                            )
                            Column(
                                modifier = Modifier.weight(1f),
                                horizontalAlignment = Alignment.Start
                            ) {
                                Text(
                                    q.topic.uppercase(),
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = PipoTextMuted,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    q.prompt,
                                    fontSize = imgPromptSize,
                                    fontWeight = FontWeight.Black,
                                    color = PipoTextMain,
                                    lineHeight = imgPromptLine,
                                    maxLines = 4,
                                    overflow = TextOverflow.Ellipsis
                                )
                                Spacer(Modifier.height(8.dp))
                                DpadFocusableCard(
                                    onClick = {
                                        if (!q.ttsText.isNullOrBlank()) {
                                            onSpeakEnglish(q.ttsText)
                                        } else {
                                            onSpeakVietnamese(q.prompt)
                                        }
                                    },
                                    containerColor = Color(0xFFE0F2FE),
                                    normalBorderColor = Color(0xFF7DD3FC),
                                    cornerRadius = 999.dp
                                ) {
                                    Text(
                                        if (!q.ttsText.isNullOrBlank()) "🔊 Nghe phát âm (TTS)" else "🔊 Đọc câu hỏi",
                                        fontSize = 13.5.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = Color(0xFF0369A1),
                                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 7.dp)
                                    )
                                }
                            }
                        }
                    } else {
                        val txtPromptSize = when {
                            promptLen <= 70 -> 24.sp
                            promptLen <= 120 -> 20.sp
                            else -> 17.sp
                        }
                        val txtPromptLine = when {
                            promptLen <= 70 -> 31.sp
                            promptLen <= 120 -> 26.sp
                            else -> 22.sp
                        }
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 28.dp, vertical = 14.dp),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            Text(
                                q.topic.uppercase(),
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = PipoTextMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Spacer(Modifier.height(6.dp))
                            Text(
                                q.prompt,
                                fontSize = txtPromptSize,
                                fontWeight = FontWeight.Black,
                                color = PipoTextMain,
                                textAlign = TextAlign.Center,
                                lineHeight = txtPromptLine,
                                maxLines = 4,
                                overflow = TextOverflow.Ellipsis
                            )
                            Spacer(Modifier.height(10.dp))
                            DpadFocusableCard(
                                onClick = {
                                    if (!q.ttsText.isNullOrBlank()) {
                                        onSpeakEnglish(q.ttsText)
                                    } else {
                                        onSpeakVietnamese(q.prompt)
                                    }
                                },
                                containerColor = Color(0xFFE0F2FE),
                                normalBorderColor = Color(0xFF7DD3FC),
                                cornerRadius = 999.dp
                            ) {
                                Text(
                                    if (!q.ttsText.isNullOrBlank()) "🔊 Nghe phát âm (TTS)" else "🔊 Đọc câu hỏi",
                                    fontSize = 13.5.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = Color(0xFF0369A1),
                                    modifier = Modifier.padding(horizontal = 18.dp, vertical = 7.dp)
                                )
                            }
                        }
                    }
                }
            }

            // 4. 2x2 Options (equal height per row, adaptive text size)
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                for (row in 0..1) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(IntrinsicSize.Max),
                        horizontalArrangement = Arrangement.spacedBy(14.dp)
                    ) {
                        for (col in 0..1) {
                            val idx = row * 2 + col
                            val optText = q.options.getOrElse(idx) { "" }
                            val isChosen = selectedOpt == idx
                            val isRight = idx == q.answerIndex
                            val bg = when {
                                selectedOpt != null && isRight -> Color(0xFFDCFCE7)
                                selectedOpt != null && isChosen && !isRight -> Color(0xFFFEE2E2)
                                else -> optionBgs[idx]
                            }
                            val border = when {
                                selectedOpt != null && isRight -> PipoGreen
                                selectedOpt != null && isChosen && !isRight -> PipoPink
                                else -> optionBorders[idx]
                            }

                            val cardMod = Modifier
                                .weight(1f)
                                .fillMaxHeight()
                                .heightIn(min = 64.dp)
                                .let { if (idx == 0) it.focusRequester(optionAFocus) else it }

                            DpadFocusableCard(
                                enabled = selectedOpt == null,
                                playDefaultClickSound = false,
                                onClick = {
                                    selectedOpt = idx
                                    val ok = idx == q.answerIndex
                                    results.add(QuizResultItem(q.id, q.subjectId, q.topic, ok))
                                    if (ok) {
                                        KidTvGuardService.playCorrect()
                                        answeredCorrectIds.add(q.id)
                                        wrongPool.removeAll { it.id == q.id }
                                        correctCount += 1
                                    } else {
                                        KidTvGuardService.playWrong()
                                        goal += profile.wrongPenaltyExtraQ
                                        if (wrongPool.none { it.id == q.id }) {
                                            wrongPool.add(q)
                                        }
                                        lockRemainingSec = profile.wrongLockSec
                                    }
                                    fetchMoreIfNeeded()
                                },
                                modifier = cardMod,
                                containerColor = bg,
                                normalBorderColor = border,
                                cornerRadius = 20.dp
                            ) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxSize()
                                        .padding(horizontal = 16.dp, vertical = 12.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(36.dp)
                                            .background(
                                                if (selectedOpt != null && isRight) PipoGreen else optionBadges[idx],
                                                RoundedCornerShape(10.dp)
                                            ),
                                        contentAlignment = Alignment.Center
                                    ) {
                                        Text(
                                            letters[idx],
                                            color = Color.White,
                                            fontSize = 16.sp,
                                            fontWeight = FontWeight.Black
                                        )
                                    }
                                    Spacer(Modifier.width(12.dp))
                                    Text(
                                        optText,
                                        modifier = Modifier.weight(1f),
                                        fontSize = optFontSize,
                                        lineHeight = optLineHeight,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = PipoTextMain,
                                        maxLines = 3,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // 5. Feedback / Next Button bar (Next button always stays visible on the right)
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
                contentAlignment = Alignment.Center
            ) {
                if (selectedOpt != null) {
                    val wasCorrect = selectedOpt == q.answerIndex
                    val rightLetter = letters.getOrElse(q.answerIndex) { "A" }
                    val wrongMsgBase = if (q.explain.isNotBlank()) {
                        "💡 ${q.explain}"
                    } else {
                        "💡 Chưa đúng rồi! Đáp án đúng là $rightLetter"
                    }
                    val penaltySuffix = if (profile.wrongPenaltyExtraQ > 0) {
                        " (+${profile.wrongPenaltyExtraQ} câu bù)"
                    } else {
                        ""
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(14.dp)
                    ) {
                        Text(
                            if (wasCorrect) "🎉 Chính xác! +5 ⭐" else "$wrongMsgBase$penaltySuffix",
                            modifier = Modifier.weight(1f),
                            fontSize = 14.sp,
                            lineHeight = 18.sp,
                            fontWeight = FontWeight.Bold,
                            color = if (wasCorrect) PipoGreen else Color(0xFFBE123C),
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis
                        )
                        DpadFocusableCard(
                            enabled = lockRemainingSec == 0,
                            playDefaultClickSound = correctCount < goal,
                            onClick = {
                                if (correctCount >= goal) {
                                    if (!submitted) {
                                        submitted = true
                                        KidTvGuardService.playUnlock()
                                        onComplete(results.toList())
                                    }
                                } else {
                                    advanceToNextQuestion()
                                }
                            },
                            modifier = Modifier.focusRequester(nextBtnFocus),
                            containerColor = if (lockRemainingSec > 0) Color(0xFFCBD5E1) else PipoGreen,
                            normalBorderColor = if (lockRemainingSec > 0) Color(0xFFCBD5E1) else PipoGreen,
                            cornerRadius = 999.dp
                        ) {
                            Text(
                                when {
                                    lockRemainingSec > 0 -> "Chờ ${lockRemainingSec}s..."
                                    correctCount >= goal -> "Mở khóa TV!"
                                    else -> "Câu tiếp →"
                                },
                                color = Color.White,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Black,
                                maxLines = 1,
                                softWrap = false,
                                modifier = Modifier.padding(horizontal = 22.dp, vertical = 9.dp)
                            )
                        }
                    }
                } else {
                    Text(
                        "Trả lời đúng $goal câu để mở ${profile.sessionDurationMin} phút xem TV cho ${profile.name}",
                        fontSize = 14.sp,
                        color = PipoTextMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }
    }
}
