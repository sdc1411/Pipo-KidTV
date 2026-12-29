package com.pipo.kidtv.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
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
import com.pipo.kidtv.data.OvertimeStatus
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
fun TimeoutScreen(
    isBedtime: Boolean,
    bedtimeLabel: String,
    standbyCountdownSec: Int,
    hdmiCecEnabled: Boolean,
    allowEarnByQuiz: Boolean,
    stars: Int = 0,
    starRewardTarget: Int = 50,
    starRewardMin: Int = 15,
    overtimeStatus: OvertimeStatus,
    onEarnMoreByQuiz: () -> Unit,
    onRedeemStars: () -> Unit = {},
    onOpenRewardStore: () -> Unit = {},
    onSendOvertimeRequest: (minutes: Int, reason: String) -> Unit,
    onResumeApproved: () -> Unit,
    onBackToLock: () -> Unit
) {
    var choosing by remember { mutableStateOf(false) }
    var reqMinutes by remember { mutableIntStateOf(10) }
    var reqReason by remember { mutableStateOf("Xem nốt tập phim") }
    val primaryFocus = remember { FocusRequester() }

    LaunchedEffect(overtimeStatus.state, choosing, isBedtime) {
        withFrameNanos {}
        delay(80L)
        runCatching { primaryFocus.requestFocus() }
    }

    val reasons = listOf("Xem nốt tập phim", "Xem bài học", "Xin thêm cuối tuần")

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink))),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            modifier = Modifier.width(680.dp),
            shape = RoundedCornerShape(32.dp),
            color = Color.White,
            shadowElevation = 18.dp
        ) {
            Column(
                modifier = Modifier.padding(36.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                when {
                    overtimeStatus.state == "approved" -> {
                        Text("🎉", fontSize = 54.sp)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Bố Mẹ đã đồng ý +${overtimeStatus.approvedMinutes ?: reqMinutes} phút!",
                            fontSize = 26.sp,
                            fontWeight = FontWeight.Black,
                            color = PipoGreen
                        )
                        Spacer(Modifier.height(10.dp))
                        Text("Nhớ giữ khoảng cách mắt an toàn khi xem nhé!", fontSize = 16.sp, color = PipoTextMuted)
                        Spacer(Modifier.height(22.dp))
                        DpadFocusableCard(
                            onClick = onResumeApproved,
                            modifier = Modifier.focusRequester(primaryFocus),
                            containerColor = PipoGreen,
                            normalBorderColor = PipoGreen
                        ) {
                            Text(
                                "▶ Tiếp tục xem TV",
                                color = Color.White,
                                fontSize = 18.sp,
                                fontWeight = FontWeight.Black,
                                modifier = Modifier.padding(horizontal = 32.dp, vertical = 14.dp)
                            )
                        }
                    }

                    overtimeStatus.state == "denied" -> {
                        Text("😴", fontSize = 54.sp)
                        Spacer(Modifier.height(8.dp))
                        Text("Hôm nay mình nghỉ mắt thôi con!", fontSize = 26.sp, fontWeight = FontWeight.Black, color = PipoPink)
                        Spacer(Modifier.height(18.dp))
                        DpadFocusableCard(
                            onClick = onBackToLock,
                            modifier = Modifier.focusRequester(primaryFocus),
                            containerColor = Color(0xFFF1F5F9),
                            normalBorderColor = PipoBorder
                        ) {
                            Text("Về màn hình chính", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = PipoTextMain, modifier = Modifier.padding(horizontal = 24.dp, vertical = 12.dp))
                        }
                    }

                    overtimeStatus.state == "waiting" -> {
                        Text("⏳", fontSize = 54.sp)
                        Spacer(Modifier.height(8.dp))
                        Text("Đang chờ Bố Mẹ duyệt...", fontSize = 26.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Đã gửi yêu cầu +${overtimeStatus.requestedMinutes} phút (\"${overtimeStatus.reason}\") tới Web PWA, Telegram & Zalo.",
                            fontSize = 16.sp,
                            color = PipoTextMuted,
                            textAlign = TextAlign.Center
                        )
                        Spacer(Modifier.height(18.dp))
                        BackToHomeButton(onBackToLock, Modifier.focusRequester(primaryFocus))
                    }

                    choosing -> {
                        Text("🙏 Xin Bố Mẹ thêm giờ", fontSize = 26.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        Spacer(Modifier.height(6.dp))
                        Text("Chọn nhanh hoặc dùng nút − / + để tự chỉnh số phút", fontSize = 15.sp, color = PipoTextMuted)
                        Spacer(Modifier.height(16.dp))

                        // Preset buttons
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            listOf(10, 15, 30).forEachIndexed { idx, m ->
                                val active = reqMinutes == m
                                DpadFocusableCard(
                                    onClick = { reqMinutes = m },
                                    modifier = if (idx == 0) Modifier.focusRequester(primaryFocus) else Modifier,
                                    containerColor = if (active) Color(0xFFFCE7F3) else Color.White,
                                    normalBorderColor = if (active) PipoPink else PipoBorder,
                                    cornerRadius = 16.dp
                                ) {
                                    Text(
                                        "+$m phút",
                                        fontSize = 17.sp,
                                        fontWeight = FontWeight.Black,
                                        color = if (active) PipoPink else PipoTextMain,
                                        modifier = Modifier.padding(horizontal = 22.dp, vertical = 10.dp)
                                    )
                                }
                            }
                        }

                        Spacer(Modifier.height(14.dp))
                        // Custom minutes stepper
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(14.dp)
                        ) {
                            DpadFocusableCard(
                                onClick = { reqMinutes = (reqMinutes - 1).coerceAtLeast(1) },
                                modifier = Modifier.size(48.dp),
                                containerColor = Color(0xFFF8FAFC),
                                normalBorderColor = PipoBorder,
                                cornerRadius = 14.dp
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Text("−", fontSize = 24.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                }
                            }
                            Text(
                                "Tự chọn: $reqMinutes phút",
                                fontSize = 22.sp,
                                fontWeight = FontWeight.Black,
                                color = PipoPink
                            )
                            DpadFocusableCard(
                                onClick = { reqMinutes = (reqMinutes + 1).coerceAtMost(120) },
                                modifier = Modifier.size(48.dp),
                                containerColor = Color(0xFFF8FAFC),
                                normalBorderColor = PipoBorder,
                                cornerRadius = 14.dp
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Text("+", fontSize = 24.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                }
                            }
                        }

                        Spacer(Modifier.height(14.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            reasons.forEach { r ->
                                val active = reqReason == r
                                DpadFocusableCard(
                                    onClick = { reqReason = r },
                                    containerColor = if (active) Color(0xFFFFEDD5) else Color(0xFFF8FAFC),
                                    normalBorderColor = if (active) PipoOrange else PipoBorder,
                                    cornerRadius = 999.dp
                                ) {
                                    Text(
                                        r,
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = if (active) Color(0xFFC2410C) else PipoTextMuted,
                                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp)
                                    )
                                }
                            }
                        }

                        Spacer(Modifier.height(22.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                            DpadFocusableCard(
                                onClick = { choosing = false },
                                containerColor = Color(0xFFF1F5F9),
                                normalBorderColor = PipoBorder,
                                cornerRadius = 16.dp
                            ) {
                                Text("Hủy", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = PipoTextMuted, modifier = Modifier.padding(horizontal = 24.dp, vertical = 12.dp))
                            }
                            DpadFocusableCard(
                                onClick = {
                                    choosing = false
                                    onSendOvertimeRequest(reqMinutes, reqReason)
                                },
                                containerColor = PipoPink,
                                normalBorderColor = PipoPink,
                                cornerRadius = 16.dp
                            ) {
                                Text("🚀 Gửi xin +${reqMinutes}p", color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Black, modifier = Modifier.padding(horizontal = 28.dp, vertical = 12.dp))
                            }
                        }
                    }

                    else -> {
                        Text(if (isBedtime) "🌙" else "🦉", fontSize = 54.sp)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            if (isBedtime) "Đã đến $bedtimeLabel rồi!" else "Hết giờ xem TV rồi!",
                            fontSize = 30.sp,
                            fontWeight = FontWeight.Black,
                            color = PipoTextMain
                        )
                        Spacer(Modifier.height(8.dp))
                        Text(
                            if (isBedtime) "Chúc con ngủ thật ngon nhé!" else "Video đã tự tạm dừng để bé nghỉ mắt một chút.",
                            fontSize = 16.sp,
                            color = PipoTextMuted
                        )
                        if (overtimeStatus.state in listOf("error", "notice") && overtimeStatus.detail.isNotBlank()) {
                            Spacer(Modifier.height(8.dp))
                            Text(overtimeStatus.detail, color = PipoPink, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                        }
                        Spacer(Modifier.height(22.dp))
                        if (!isBedtime) {
                            Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                                if (allowEarnByQuiz) {
                                    DpadFocusableCard(
                                        onClick = onEarnMoreByQuiz,
                                        containerColor = PipoGreen,
                                        normalBorderColor = PipoGreen,
                                        cornerRadius = 18.dp
                                    ) {
                                        Text(
                                            "📝 Làm thêm bài tập",
                                            color = Color.White,
                                            fontSize = 16.sp,
                                            fontWeight = FontWeight.Black,
                                            modifier = Modifier.padding(horizontal = 22.dp, vertical = 14.dp)
                                        )
                                    }
                                }
                                DpadFocusableCard(
                                    onClick = { choosing = true },
                                    modifier = Modifier.focusRequester(primaryFocus),
                                    containerColor = PipoPink,
                                    normalBorderColor = PipoPink,
                                    cornerRadius = 18.dp
                                ) {
                                    Text(
                                        "🙏 Xin Bố Mẹ thêm giờ",
                                        color = Color.White,
                                        fontSize = 16.sp,
                                        fontWeight = FontWeight.Black,
                                        modifier = Modifier.padding(horizontal = 24.dp, vertical = 14.dp)
                                    )
                                }
                            }
                            if (stars >= starRewardTarget) {
                                Spacer(Modifier.height(12.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                                    DpadFocusableCard(
                                        onClick = onRedeemStars,
                                        containerColor = Color(0xFFD97706),
                                        normalBorderColor = Color(0xFFF59E0B),
                                        cornerRadius = 18.dp
                                    ) {
                                        Text(
                                            "⭐ Đổi $starRewardTarget sao (+${starRewardMin}p)",
                                            color = Color.White,
                                            fontSize = 15.sp,
                                            fontWeight = FontWeight.Black,
                                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 12.dp)
                                        )
                                    }
                                    DpadFocusableCard(
                                        onClick = onOpenRewardStore,
                                        containerColor = Color(0xFFFFF5F8),
                                        normalBorderColor = Color(0xFFF9A8D4),
                                        cornerRadius = 18.dp
                                    ) {
                                        Text(
                                            "🎁 Cửa hàng quà",
                                            color = PipoPink,
                                            fontSize = 15.sp,
                                            fontWeight = FontWeight.Black,
                                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 12.dp)
                                        )
                                    }
                                }
                            } else {
                                Spacer(Modifier.height(12.dp))
                                DpadFocusableCard(
                                    onClick = onOpenRewardStore,
                                    containerColor = Color(0xFFFFF5F8),
                                    normalBorderColor = Color(0xFFF9A8D4),
                                    cornerRadius = 18.dp
                                ) {
                                    Text(
                                        "🎁 Cửa hàng quà",
                                        color = PipoPink,
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.Black,
                                        modifier = Modifier.padding(horizontal = 20.dp, vertical = 10.dp)
                                    )
                                }
                            }
                            Spacer(Modifier.height(14.dp))
                        }
                        BackToHomeButton(
                            onBackToLock,
                            if (isBedtime) Modifier.focusRequester(primaryFocus) else Modifier
                        )
                        Spacer(Modifier.height(18.dp))
                        if (hdmiCecEnabled) {
                            Surface(shape = RoundedCornerShape(999.dp), color = Color(0xFFFFF7ED)) {
                                Text(
                                    "⏻ Tự đưa TV về Standby sau ${standbyCountdownSec}s",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = Color(0xFFC2410C),
                                    modifier = Modifier.padding(horizontal = 18.dp, vertical = 8.dp)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

/** Way out of a blocked screen: another child's profile or the parent PIN are on the lock screen. */
@Composable
private fun BackToHomeButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    DpadFocusableCard(
        onClick = onClick,
        modifier = modifier,
        containerColor = Color(0xFFF1F5F9),
        normalBorderColor = PipoBorder,
        cornerRadius = 16.dp
    ) {
        Text(
            "🏠 Đổi bé / Bố Mẹ",
            fontSize = 15.sp,
            fontWeight = FontWeight.Bold,
            color = PipoTextMain,
            modifier = Modifier.padding(horizontal = 24.dp, vertical = 11.dp)
        )
    }
}
