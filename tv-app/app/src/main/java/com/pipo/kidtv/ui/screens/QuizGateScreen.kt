package com.pipo.kidtv.ui.screens

import android.graphics.Bitmap
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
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
import com.pipo.kidtv.data.StarScoring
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
    tvToken: String = "",
    autoReadQuestions: Boolean = true,
    ttsReadExplain: Boolean = true,
    studyOnly: Boolean = false,
    onSpeakEnglish: (String) -> Unit,
    onSpeakEnglishSlow: (String) -> Unit = {},
    onSpeakVietnamese: (String) -> Unit = {},
    onNeedMoreQuestions: suspend (excludeIds: List<String>) -> List<QuizQuestion> = { emptyList() },
    onQuestionShown: (String) -> Unit = {},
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
    val baseGoal = remember(profile.id, sessionKey) { profile.questionsToUnlock.coerceAtLeast(1) }
    // Extra makeup questions on top of the goal, from the family's wrong-answer penalty
    var extraRequired by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    val requiredCount = baseGoal + extraRequired
    var primaryCorrect by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var makeupCorrect by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var pendingMakeup by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var currentIsMakeup by remember(profile.id, sessionKey) { mutableStateOf(false) }
    var selectedOpt by remember(profile.id, sessionKey) { mutableStateOf<Int?>(null) }
    // Pressing OK twice on finish must not submit the quiz (and earn its stars) twice.
    var submitted by remember(profile.id, sessionKey) { mutableStateOf(false) }
    var lockRemainingSec by remember(profile.id, sessionKey) { mutableIntStateOf(0) }
    var loadingMore by remember(profile.id, sessionKey) { mutableStateOf(false) }
    var showExitConfirm by remember(profile.id, sessionKey) { mutableStateOf(false) }
    val results = remember(profile.id, sessionKey) { mutableStateListOf<QuizResultItem>() }
    val answeredCorrectIds = remember(profile.id, sessionKey) { mutableSetOf<String>() }
    val wrongPool = remember(profile.id, sessionKey) { mutableStateListOf<QuizQuestion>() }
    val seenIds = remember(profile.id, sessionKey) { mutableSetOf<String>().apply { add(questions.first().id) } }
    val solvedCount = primaryCorrect + makeupCorrect
    val liveScore = StarScoring.compute(results, baseGoal)

    val optionAFocus = remember { FocusRequester() }
    val nextBtnFocus = remember { FocusRequester() }
    val stayBtnFocus = remember { FocusRequester() }

    BackHandler(enabled = !submitted) {
        showExitConfirm = !showExitConfirm
    }

    LaunchedEffect(showExitConfirm) {
        if (showExitConfirm) {
            withFrameNanos {}
            delay(60L)
            runCatching { stayBtnFocus.requestFocus() }
        } else if (selectedOpt != null && lockRemainingSec == 0) {
            withFrameNanos {}
            delay(60L)
            runCatching { nextBtnFocus.requestFocus() }
        } else {
            withFrameNanos {}
            delay(60L)
            runCatching { optionAFocus.requestFocus() }
        }
    }

    val q = currentQuestion
    val subject = subjects.firstOrNull { it.id == q.subjectId }
    val subColor = parseColorSafe(subject?.colorHex ?: "#E41E66", PipoPink)
    val subBg = parseColorSafe(subject?.bgHex ?: "#FCE7F3", Color(0xFFFCE7F3))
    val questionBitmap by produceState<Bitmap?>(
        initialValue = null,
        key1 = q.imageUrl,
        key2 = serverBaseUrl
    ) {
        value = QuestionImageLoader.load(serverBaseUrl, q.imageUrl, tvToken)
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

    fun addPenalty() {
        // One makeup replaces the missed question; any further ones are on top of the goal.
        val penalty = profile.wrongPenaltyExtraQ.coerceAtLeast(0)
        pendingMakeup += penalty
        extraRequired += (penalty - 1).coerceAtLeast(0)
    }

    fun advanceToNextQuestion() {
        // Queue makeup questions once primary slots are filled or primary deck runs short
        var foundIdx = -1
        for (i in (queueIndex + 1) until questionQueue.size) {
            if (questionQueue[i].id !in answeredCorrectIds) {
                foundIdx = i
                break
            }
        }
        val needForceMakeup = pendingMakeup > 0 && (primaryCorrect >= (requiredCount - pendingMakeup).coerceAtLeast(0))
        if (!needForceMakeup && foundIdx >= 0) {
            queueIndex = foundIdx
            currentQuestion = questionQueue[foundIdx]
            currentIsMakeup = false
        } else if (wrongPool.isNotEmpty()) {
            val nextWrong = wrongPool.removeAt(0)
            currentQuestion = nextWrong
            currentIsMakeup = pendingMakeup > 0
        } else if (foundIdx >= 0) {
            queueIndex = foundIdx
            currentQuestion = questionQueue[foundIdx]
            currentIsMakeup = pendingMakeup > 0
        } else {
            val nextIdx = (queueIndex + 1) % questionQueue.size
            queueIndex = nextIdx
            currentQuestion = questionQueue[nextIdx]
            currentIsMakeup = pendingMakeup > 0
        }
        seenIds.add(currentQuestion.id)
        selectedOpt = null
        stepCounter += 1
        fetchMoreIfNeeded()
    }

    LaunchedEffect(stepCounter) {
        onQuestionShown(q.id)
        withFrameNanos {}
        delay(80L)
        if (!showExitConfirm) {
            runCatching { optionAFocus.requestFocus() }
        }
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

    BoxWithConstraints(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
    ) {
        val isCompact = maxWidth < 620.dp
        val hPad = if (isCompact) 16.dp else 36.dp
        val vPad = if (isCompact) 14.dp else 18.dp
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(horizontal = hPad, vertical = vPad)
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
                    DpadFocusableCard(onClick = { showExitConfirm = true }, cornerRadius = 999.dp) {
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
                    "Đúng $solvedCount/$requiredCount • +${liveScore.starsEarned} ⭐",
                    fontSize = if (isCompact) 14.sp else 17.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain,
                    maxLines = 1,
                    softWrap = false
                )
            }

            // 2. Progress bar
            val progress = (solvedCount.toFloat() / requiredCount.coerceAtLeast(1)).coerceIn(0f, 1f)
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
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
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
                                    if (!q.ttsText.isNullOrBlank()) {
                                        DpadFocusableCard(
                                            onClick = { onSpeakEnglishSlow(q.ttsText) },
                                            containerColor = Color(0xFFF0FDF4),
                                            normalBorderColor = Color(0xFF86EFAC),
                                            cornerRadius = 999.dp
                                        ) {
                                            Text(
                                                "🐢 Nghe chậm",
                                                fontSize = 13.5.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = Color(0xFF166534),
                                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp)
                                            )
                                        }
                                    }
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
                                if (currentIsMakeup) "🔄 CÂU BÙ (+2⭐) • ${q.topic.uppercase()}" else "✨ CÂU CHÍNH (+5⭐) • ${q.topic.uppercase()}",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = if (currentIsMakeup) Color(0xFFC2410C) else PipoTextMuted,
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
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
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
                                if (!q.ttsText.isNullOrBlank()) {
                                    DpadFocusableCard(
                                        onClick = { onSpeakEnglishSlow(q.ttsText) },
                                        containerColor = Color(0xFFF0FDF4),
                                        normalBorderColor = Color(0xFF86EFAC),
                                        cornerRadius = 999.dp
                                    ) {
                                        Text(
                                            "🐢 Nghe chậm",
                                            fontSize = 13.5.sp,
                                            fontWeight = FontWeight.ExtraBold,
                                            color = Color(0xFF166534),
                                            modifier = Modifier.padding(horizontal = 16.dp, vertical = 7.dp)
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 4. Options grid (1 col on narrow phone portrait, 1x2 or 2x2 on TV/landscape)
            val isTwoChoice = q.options.size == 2
            val useSingleCol = isCompact && !isTwoChoice
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (useSingleCol) {
                    q.options.forEachIndexed { idx, optText ->
                        val isChosen = selectedOpt == idx
                        val isRight = idx == q.answerIndex
                        val bg = when {
                            selectedOpt != null && isRight -> Color(0xFFDCFCE7)
                            selectedOpt != null && isChosen && !isRight -> Color(0xFFFEE2E2)
                            else -> optionBgs[idx % 4]
                        }
                        val border = when {
                            selectedOpt != null && isRight -> PipoGreen
                            selectedOpt != null && isChosen && !isRight -> PipoPink
                            else -> optionBorders[idx % 4]
                        }
                        DpadFocusableCard(
                            enabled = selectedOpt == null,
                            playDefaultClickSound = false,
                            onClick = {
                                selectedOpt = idx
                                val ok = idx == q.answerIndex
                                results.add(QuizResultItem(q.id, q.subjectId, q.topic, ok, isMakeup = currentIsMakeup))
                                if (ok) {
                                    KidTvGuardService.playCorrect()
                                    answeredCorrectIds.add(q.id)
                                    wrongPool.removeAll { it.id == q.id }
                                    if (currentIsMakeup) {
                                        makeupCorrect += 1
                                        pendingMakeup = (pendingMakeup - 1).coerceAtLeast(0)
                                    } else {
                                        primaryCorrect += 1
                                    }
                                } else {
                                    KidTvGuardService.playWrong()
                                    if (!currentIsMakeup) addPenalty()
                                    if (wrongPool.none { it.id == q.id }) wrongPool.add(q)
                                    lockRemainingSec = profile.wrongLockSec
                                    if (ttsReadExplain) {
                                        val rightAnswerText = q.options.getOrElse(q.answerIndex) { "" }
                                        val spokenExplain = q.explain.ifBlank {
                                            "Chưa đúng rồi. Đáp án đúng là $rightAnswerText"
                                        }
                                        scope.launch {
                                            delay(450L)
                                            onSpeakVietnamese(spokenExplain)
                                        }
                                    }
                                }
                                fetchMoreIfNeeded()
                            },
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(min = 56.dp)
                                .let { if (idx == 0) it.focusRequester(optionAFocus) else it },
                            containerColor = bg,
                            normalBorderColor = border,
                            cornerRadius = 18.dp
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(32.dp)
                                        .background(
                                            if (selectedOpt != null && isRight) PipoGreen else optionBadges[idx % 4],
                                            RoundedCornerShape(9.dp)
                                        ),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(letters[idx], color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.Black)
                                }
                                Spacer(Modifier.width(12.dp))
                                Text(
                                    optText,
                                    modifier = Modifier.weight(1f),
                                    fontSize = 15.sp,
                                    lineHeight = 20.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = PipoTextMain,
                                    maxLines = 3,
                                    overflow = TextOverflow.Ellipsis
                                )
                            }
                        }
                    }
                } else {
                val rowCount = if (isTwoChoice) 1 else 2
                for (row in 0 until rowCount) {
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
                                .heightIn(min = if (isTwoChoice) 84.dp else 64.dp)
                                .let { if (idx == 0) it.focusRequester(optionAFocus) else it }

                            DpadFocusableCard(
                                enabled = selectedOpt == null,
                                playDefaultClickSound = false,
                                onClick = {
                                    selectedOpt = idx
                                    val ok = idx == q.answerIndex
                                    results.add(QuizResultItem(q.id, q.subjectId, q.topic, ok, isMakeup = currentIsMakeup))
                                    if (ok) {
                                        KidTvGuardService.playCorrect()
                                        answeredCorrectIds.add(q.id)
                                        wrongPool.removeAll { it.id == q.id }
                                        if (currentIsMakeup) {
                                            makeupCorrect += 1
                                            pendingMakeup = (pendingMakeup - 1).coerceAtLeast(0)
                                        } else {
                                            primaryCorrect += 1
                                        }
                                    } else {
                                        KidTvGuardService.playWrong()
                                        if (!currentIsMakeup) addPenalty()
                                        if (wrongPool.none { it.id == q.id }) {
                                            wrongPool.add(q)
                                        }
                                        lockRemainingSec = profile.wrongLockSec
                                        if (ttsReadExplain) {
                                            val rightAnswerText = q.options.getOrElse(q.answerIndex) { "" }
                                            val spokenExplain = q.explain.ifBlank {
                                                "Chưa đúng rồi. Đáp án đúng là $rightAnswerText"
                                            }
                                            scope.launch {
                                                delay(450L)
                                                onSpeakVietnamese(spokenExplain)
                                            }
                                        }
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
                    val okText = if (currentIsMakeup) "🔄 Đúng câu bù! +2 ⭐" else "🎉 Chính xác! +5 ⭐"
                    val badSuffix = if (currentIsMakeup) " (−1 ⭐ • hỏi lại)" else " (−1 ⭐ • chuyển câu bù +2⭐)"
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(14.dp)
                    ) {
                        Text(
                            if (wasCorrect) okText else "$wrongMsgBase$badSuffix",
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
                            playDefaultClickSound = solvedCount < requiredCount,
                            onClick = {
                                if (solvedCount >= requiredCount) {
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
                                    solvedCount >= requiredCount -> if (studyOnly) "Xem tổng kết ⭐" else "Mở khóa TV!"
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
                        if (studyOnly) {
                            "Đúng +5⭐ · Sai −1⭐ · Câu bù +2⭐"
                        } else {
                            "Đúng $baseGoal câu mở ${profile.sessionDurationMin}p • Đúng +5⭐ · Sai −1⭐ · Bù +2⭐"
                        },
                        fontSize = if (isCompact) 12.sp else 14.sp,
                        color = PipoTextMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }

        if (showExitConfirm) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A)),
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    modifier = Modifier.widthIn(max = 460.dp),
                    shape = RoundedCornerShape(28.dp),
                    color = Color.White,
                    shadowElevation = 20.dp
                ) {
                    Column(
                        modifier = Modifier.padding(horizontal = 28.dp, vertical = 24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text("🤔", fontSize = 44.sp)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Thoát bài tập đang làm?",
                            fontSize = 22.sp,
                            fontWeight = FontWeight.Black,
                            color = PipoTextMain,
                            textAlign = TextAlign.Center
                        )
                        Spacer(Modifier.height(10.dp))
                        Text(
                            "Con đang làm dở bài tập (đã đúng $solvedCount/$requiredCount câu). " +
                                "Thoát bây giờ sẽ không được cộng sao lượt này!",
                            fontSize = 15.sp,
                            color = PipoTextMuted,
                            textAlign = TextAlign.Center,
                            lineHeight = 22.sp
                        )
                        Spacer(Modifier.height(20.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(12.dp)
                        ) {
                            DpadFocusableCard(
                                onClick = {
                                    showExitConfirm = false
                                    onBack()
                                },
                                modifier = Modifier.weight(1f),
                                containerColor = Color(0xFFF1F5F9),
                                normalBorderColor = Color(0xFFCBD5E1),
                                cornerRadius = 16.dp
                            ) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(vertical = 12.dp),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(
                                        "Thoát bài tập",
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = Color(0xFFBE123C)
                                    )
                                }
                            }
                            DpadFocusableCard(
                                onClick = { showExitConfirm = false },
                                modifier = Modifier
                                    .weight(1f)
                                    .focusRequester(stayBtnFocus),
                                containerColor = PipoPink,
                                normalBorderColor = PipoPink,
                                cornerRadius = 16.dp
                            ) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(vertical = 12.dp),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(
                                        "Tiếp tục làm bài",
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.Black,
                                        color = Color.White
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
        }
    }
}
