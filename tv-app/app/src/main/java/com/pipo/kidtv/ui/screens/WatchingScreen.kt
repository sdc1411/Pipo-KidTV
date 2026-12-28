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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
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
import com.pipo.kidtv.ui.components.DpadFocusableCard
import com.pipo.kidtv.ui.theme.PipoGreen
import com.pipo.kidtv.ui.theme.PipoOrange
import com.pipo.kidtv.ui.theme.PipoPastelCream
import com.pipo.kidtv.ui.theme.PipoPastelPink
import com.pipo.kidtv.ui.theme.PipoPastelSky
import com.pipo.kidtv.ui.theme.PipoPink
import com.pipo.kidtv.ui.theme.PipoTextMain
import com.pipo.kidtv.ui.theme.PipoTextMuted
import kotlinx.coroutines.delay

/** Shown when the child opens this app while a session is running. */
@Composable
fun WatchingScreen(
    childName: String,
    sessionRemainingSec: Int,
    needsQuizNextTime: Boolean,
    onContinue: () -> Unit,
    onStop: () -> Unit
) {
    // Focus starts on "continue" so a stray OK press cannot end the session
    val continueFocus = remember { FocusRequester() }
    LaunchedEffect(Unit) {
        withFrameNanos {}
        delay(80L)
        runCatching { continueFocus.requestFocus() }
    }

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
                Text("📺", fontSize = 54.sp)
                Spacer(Modifier.height(8.dp))
                Text("$childName đang xem TV", fontSize = 26.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                Spacer(Modifier.height(8.dp))
                Text(
                    "Phiên này còn %02d:%02d".format(sessionRemainingSec / 60, sessionRemainingSec % 60),
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoPink
                )
                Spacer(Modifier.height(10.dp))
                Text(
                    "Nghỉ sớm thì số phút chưa xem vẫn để dành trong hôm nay." +
                        if (needsQuizNextTime) "\nLần sau con làm bài để mở phiên mới nhé!" else "",
                    fontSize = 16.sp,
                    color = PipoTextMuted,
                    textAlign = TextAlign.Center
                )
                Spacer(Modifier.height(22.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    DpadFocusableCard(
                        onClick = onContinue,
                        modifier = Modifier.focusRequester(continueFocus),
                        containerColor = PipoGreen,
                        normalBorderColor = PipoGreen,
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            "▶ Xem tiếp",
                            color = Color.White,
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 28.dp, vertical = 14.dp)
                        )
                    }
                    DpadFocusableCard(
                        onClick = onStop,
                        containerColor = PipoOrange,
                        normalBorderColor = PipoOrange,
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            "⏸ Cất giờ, nghỉ xem",
                            color = Color.White,
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 28.dp, vertical = 14.dp)
                        )
                    }
                }
            }
        }
    }
}
