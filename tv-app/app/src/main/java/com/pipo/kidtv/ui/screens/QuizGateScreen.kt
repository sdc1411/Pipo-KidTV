package com.pipo.kidtv.ui.screens

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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

@Composable
fun QuizGateScreen(
    profile: TvProfile,
    subjects: List<TvSubject>,
    questions: List<QuizQuestion>,
    serverBaseUrl: String = "",
    autoReadQuestions: Boolean = true,
    onSpeakEnglish: (String) -> Unit,
    onSpeakVietnamese: (String) -> Unit = {},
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
            Text("Đang chuẩn bị bài tập cho ${profile.name}...", fontSize = 24.sp, fontWeight = FontWeight.Bold)
        }
        return
    }

    var currentIndex by remember { mutableIntStateOf(0) }
    var correctCount by remember { mutableIntStateOf(0) }
    var goal by remember { mutableIntStateOf(profile.questionsToUnlock.coerceAtLeast(1)) }
    var selectedOpt by remember { mutableStateOf<Int?>(null) }
    var lockRemainingSec by remember { mutableIntStateOf(0) }
    val results = remember { mutableStateListOf<QuizResultItem>() }
    val optionAFocus = remember { FocusRequester() }
    val nextBtnFocus = remember { FocusRequester() }

    val q = questions[currentIndex % questions.size]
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

    LaunchedEffect(currentIndex, questions.size) {
        withFrameNanos {}
        delay(80L)
        runCatching { optionAFocus.requestFocus() }
        if (!q.ttsText.isNullOrBlank()) {
            delay(220L)
            onSpeakEnglish(q.ttsText)
        } else if (autoReadQuestions) {
            delay(220L)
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

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(horizontal = 42.dp, vertical = 26.dp)
    ) {
        Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.SpaceBetween) {
            // Top bar
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    DpadFocusableCard(onClick = onBack, cornerRadius = 999.dp) {
                        Text(
                            "← Đổi bé",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            color = PipoTextMuted,
                            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                        )
                    }
                    Surface(shape = CircleShape, color = subBg) {
                        Text(
                            "${subject?.icon ?: "📘"} ${subject?.name ?: q.subjectId} • ${q.gradeGroup}",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = subColor,
                            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                        )
                    }
                    if (q.examPack.isNotBlank()) {
                        Surface(shape = CircleShape, color = Color(0xFFFFEDD5)) {
                            Text(
                                "📌 ${q.examPack}",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = Color(0xFFC2410C),
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                                modifier = Modifier
                                    .widthIn(max = 260.dp)
                                    .padding(horizontal = 14.dp, vertical = 7.dp)
                            )
                        }
                    }
                }
                Text(
                    "Đúng $correctCount/$goal câu  •  ⭐ ${profile.stars}",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain
                )
            }

            // Progress bar
            val progress = (correctCount.toFloat() / goal.coerceAtLeast(1)).coerceIn(0f, 1f)
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(12.dp)
                    .background(Color.White, CircleShape)
            ) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(progress)
                        .fillMaxHeight()
                        .background(Brush.horizontalGradient(listOf(PipoPink, PipoOrange, PipoGreen)), CircleShape)
                )
            }

            // Question Card
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(28.dp),
                color = Color.White,
                shadowElevation = 8.dp
            ) {
                val bmp = questionBitmap
                if (bmp != null) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 24.dp, vertical = 18.dp),
                        horizontalArrangement = Arrangement.spacedBy(22.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Image(
                            bitmap = bmp.asImageBitmap(),
                            contentDescription = "Hình minh họa câu hỏi",
                            contentScale = ContentScale.Fit,
                            modifier = Modifier
                                .widthIn(max = 260.dp)
                                .heightIn(max = 150.dp)
                                .clip(RoundedCornerShape(16.dp))
                                .background(Color(0xFFF8FAFC))
                        )
                        Column(
                            modifier = Modifier.weight(1f),
                            horizontalAlignment = Alignment.Start
                        ) {
                            Text(
                                q.topic.uppercase(),
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = PipoTextMuted
                            )
                            Spacer(Modifier.height(6.dp))
                            Text(
                                q.prompt,
                                fontSize = 22.sp,
                                fontWeight = FontWeight.Black,
                                color = PipoTextMain,
                                lineHeight = 29.sp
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
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = Color(0xFF0369A1),
                                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                                )
                            }
                        }
                    }
                } else {
                    Column(
                        modifier = Modifier.padding(horizontal = 32.dp, vertical = 24.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text(
                            q.topic.uppercase(),
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                            color = PipoTextMuted
                        )
                        Spacer(Modifier.height(8.dp))
                        Text(
                            q.prompt,
                            fontSize = 26.sp,
                            fontWeight = FontWeight.Black,
                            color = PipoTextMain,
                            textAlign = TextAlign.Center,
                            lineHeight = 34.sp
                        )
                        Spacer(Modifier.height(14.dp))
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
                                fontSize = 15.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = Color(0xFF0369A1),
                                modifier = Modifier.padding(horizontal = 20.dp, vertical = 9.dp)
                            )
                        }
                    }
                }
            }

            // 2x2 Options
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                for (row in 0..1) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(16.dp)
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

                            DpadFocusableCard(
                                enabled = selectedOpt == null,
                                playDefaultClickSound = false,
                                onClick = {
                                    selectedOpt = idx
                                    val ok = idx == q.answerIndex
                                    results.add(QuizResultItem(q.id, q.subjectId, q.topic, ok))
                                    if (ok) {
                                        KidTvGuardService.playCorrect()
                                        correctCount += 1
                                    } else {
                                        KidTvGuardService.playWrong()
                                        goal += profile.wrongPenaltyExtraQ
                                        lockRemainingSec = profile.wrongLockSec
                                    }
                                },
                                modifier = if (idx == 0) Modifier.weight(1f).focusRequester(optionAFocus) else Modifier.weight(1f),
                                containerColor = bg,
                                normalBorderColor = border,
                                cornerRadius = 22.dp
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 20.dp, vertical = 18.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(42.dp)
                                            .background(
                                                if (selectedOpt != null && isRight) PipoGreen else optionBadges[idx],
                                                RoundedCornerShape(12.dp)
                                            ),
                                        contentAlignment = Alignment.Center
                                    ) {
                                        Text(
                                            letters[idx],
                                            color = Color.White,
                                            fontSize = 18.sp,
                                            fontWeight = FontWeight.Black
                                        )
                                    }
                                    Spacer(Modifier.width(14.dp))
                                    Text(
                                        optText,
                                        fontSize = 20.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = PipoTextMain
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Feedback / Next Button
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(54.dp),
                contentAlignment = Alignment.Center
            ) {
                if (selectedOpt != null) {
                    val wasCorrect = selectedOpt == q.answerIndex
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(16.dp)
                    ) {
                        Text(
                            if (wasCorrect) "🎉 Chính xác! +5 ⭐"
                            else "💡 ${q.explain} (+${profile.wrongPenaltyExtraQ} câu bù)",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            color = if (wasCorrect) PipoGreen else Color(0xFFBE123C)
                        )
                        DpadFocusableCard(
                            enabled = lockRemainingSec == 0,
                            playDefaultClickSound = correctCount < goal,
                            onClick = {
                                if (correctCount >= goal) {
                                    KidTvGuardService.playUnlock()
                                    onComplete(results.toList())
                                } else {
                                    selectedOpt = null
                                    currentIndex += 1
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
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Black,
                                modifier = Modifier.padding(horizontal = 22.dp, vertical = 10.dp)
                            )
                        }
                    }
                } else {
                    Text(
                        "Trả lời đúng $goal câu để mở ${profile.sessionDurationMin} phút xem TV cho ${profile.name}",
                        fontSize = 15.sp,
                        color = PipoTextMuted
                    )
                }
            }
        }
    }
}
