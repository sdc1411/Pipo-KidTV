package com.pipo.kidtv.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.QuizSummaryData
import com.pipo.kidtv.data.RewardItem
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.ui.components.DpadFocusableCard
import com.pipo.kidtv.ui.theme.PipoBorder
import com.pipo.kidtv.ui.theme.PipoGreen
import com.pipo.kidtv.ui.theme.PipoOrange
import com.pipo.kidtv.ui.theme.PipoPastelCream
import com.pipo.kidtv.ui.theme.PipoPastelPink
import com.pipo.kidtv.ui.theme.PipoPastelSky
import com.pipo.kidtv.ui.theme.PipoPink
import com.pipo.kidtv.ui.theme.PipoTextMain
import com.pipo.kidtv.ui.theme.PipoTextMuted
import kotlinx.coroutines.delay

@Composable
fun QuizSummaryScreen(
    profile: TvProfile,
    summary: QuizSummaryData,
    rewards: List<RewardItem>,
    onOpenStore: () -> Unit,
    onPracticeAgain: () -> Unit,
    onBackHome: () -> Unit
) {
    val primaryFocus = remember { FocusRequester() }
    LaunchedEffect(Unit) {
        withFrameNanos {}
        delay(80L)
        runCatching { primaryFocus.requestFocus() }
    }

    val eligible = rewards
        .filter { it.enabled && (it.childId.isBlank() || it.childId == profile.id) }
        .sortedBy { it.starCost }
    val goal = eligible.firstOrNull { it.starCost > summary.totalStars } ?: eligible.lastOrNull()

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(24.dp),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            modifier = Modifier
                .widthIn(max = 660.dp)
                .fillMaxWidth(),
            shape = RoundedCornerShape(30.dp),
            color = Color.White,
            shadowElevation = 14.dp
        ) {
            Column(
                modifier = Modifier
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 28.dp, vertical = 24.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(if (summary.wrongCount == 0) "🏆" else "🎉", fontSize = 52.sp)
                Spacer(Modifier.height(6.dp))
                Text(
                    if (summary.wrongCount == 0) "Xuất sắc! Không sai câu nào!" else "Hoàn thành lượt tích sao!",
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain,
                    textAlign = TextAlign.Center
                )
                Spacer(Modifier.height(10.dp))
                Surface(shape = CircleShape, color = Color(0xFFFEF3C7)) {
                    Text(
                        "+${summary.starsEarned} ⭐ vào ví sao",
                        fontSize = 22.sp,
                        fontWeight = FontWeight.Black,
                        color = Color(0xFF92400E),
                        modifier = Modifier.padding(horizontal = 22.dp, vertical = 8.dp)
                    )
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "Không mở TV, không trừ giờ xem hôm nay • Ví hiện có: ⭐ ${summary.totalStars}",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    color = PipoTextMuted,
                    textAlign = TextAlign.Center
                )

                Spacer(Modifier.height(14.dp))
                Surface(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(18.dp),
                    color = Color(0xFFF8FAFC)
                ) {
                    Column(
                        modifier = Modifier.padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        BreakdownRow("✨ Câu đúng ngay (${summary.primaryCorrect} × +5)", "+${summary.primaryCorrect * 5} ⭐", PipoGreen)
                        BreakdownRow("🔄 Câu bù đúng (${summary.makeupCorrect} × +2)", "+${summary.makeupCorrect * 2} ⭐", PipoOrange)
                        BreakdownRow("❌ Trả lời sai (${summary.wrongCount} × −1)", "−${summary.wrongCount} ⭐", Color(0xFFBE123C))
                        BreakdownRow("Tổng cộng vào ví (tối thiểu 0)", "+${summary.starsEarned} ⭐", Color(0xFFB45309))
                    }
                }

                if (goal != null) {
                    val pct = (summary.totalStars.toFloat() / goal.starCost.coerceAtLeast(1)).coerceIn(0f, 1f)
                    val remain = (goal.starCost - summary.totalStars).coerceAtLeast(0)
                    Spacer(Modifier.height(14.dp))
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(18.dp),
                        color = Color(0xFFFFF7ED)
                    ) {
                        Column(modifier = Modifier.padding(14.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(
                                    "${goal.icon} Mục tiêu: ${goal.title}",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = PipoTextMain
                                )
                                Text(
                                    "${summary.totalStars}/${goal.starCost} ⭐",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Black,
                                    color = Color(0xFFB45309)
                                )
                            }
                            Spacer(Modifier.height(6.dp))
                            Box(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(8.dp)
                                    .background(Color(0xFFFED7AA), CircleShape)
                            ) {
                                Box(
                                    modifier = Modifier
                                        .fillMaxWidth(pct)
                                        .height(8.dp)
                                        .background(PipoOrange, CircleShape)
                                )
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(
                                if (remain > 0) "Còn thiếu $remain ⭐ nữa là đổi được rồi!" else "Đủ sao rồi! Vào cửa hàng đổi quà ngay thôi!",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF9A3412)
                            )
                        }
                    }
                }

                Spacer(Modifier.height(18.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterHorizontally)
                ) {
                    DpadFocusableCard(
                        onClick = onOpenStore,
                        modifier = Modifier.focusRequester(primaryFocus),
                        containerColor = PipoPink,
                        normalBorderColor = PipoPink,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "🎁 Đổi quà",
                            color = Color.White,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 11.dp)
                        )
                    }
                    DpadFocusableCard(
                        onClick = onPracticeAgain,
                        containerColor = PipoOrange,
                        normalBorderColor = PipoOrange,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "📝 Làm thêm",
                            color = Color.White,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 11.dp)
                        )
                    }
                    DpadFocusableCard(
                        onClick = onBackHome,
                        containerColor = Color(0xFFF1F5F9),
                        normalBorderColor = PipoBorder,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "🏠 Trang chủ",
                            color = PipoTextMain,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 11.dp)
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun BreakdownRow(label: String, value: String, color: Color) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(label, fontSize = 14.sp, fontWeight = FontWeight.Bold, color = PipoTextMain)
        Text(value, fontSize = 14.sp, fontWeight = FontWeight.Black, color = color)
    }
}
