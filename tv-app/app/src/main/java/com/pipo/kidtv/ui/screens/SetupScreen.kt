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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.ui.components.DpadFocusableCard
import com.pipo.kidtv.ui.theme.PipoPastelCream
import com.pipo.kidtv.ui.theme.PipoPastelPink
import com.pipo.kidtv.ui.theme.PipoPastelSky
import com.pipo.kidtv.ui.theme.PipoPink
import com.pipo.kidtv.ui.theme.PipoTextMain
import com.pipo.kidtv.ui.theme.PipoTextMuted
import kotlinx.coroutines.delay

@Composable
fun SetupScreen(
    initialUrl: String,
    initialToken: String,
    errorMessage: String?,
    onConnect: (url: String, token: String) -> Unit
) {
    var serverUrl by remember { mutableStateOf(initialUrl) }
    var tvToken by remember { mutableStateOf(initialToken) }
    val connectFocus = remember { FocusRequester() }

    LaunchedEffect(Unit) {
        withFrameNanos {}
        delay(80L)
        runCatching { connectFocus.requestFocus() }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink))),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            modifier = Modifier.width(620.dp),
            shape = RoundedCornerShape(32.dp),
            color = Color.White,
            shadowElevation = 18.dp
        ) {
            Column(
                modifier = Modifier.padding(36.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(18.dp)
                            .background(PipoPink, CircleShape)
                    )
                    Spacer(Modifier.width(10.dp))
                    Text("PIPO KidTV", fontSize = 30.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                }
                Spacer(Modifier.height(8.dp))
                Text(
                    "Ghép đôi FPT Play 650 với Companion Server (LXC)",
                    fontSize = 16.sp,
                    color = PipoTextMuted
                )
                Spacer(Modifier.height(22.dp))
                OutlinedTextField(
                    modifier = Modifier.fillMaxWidth(),
                    value = serverUrl,
                    onValueChange = { serverUrl = it },
                    label = { Text("Địa chỉ Server (HTTP)") },
                    singleLine = true
                )
                Spacer(Modifier.height(14.dp))
                OutlinedTextField(
                    modifier = Modifier.fillMaxWidth(),
                    value = tvToken,
                    onValueChange = { tvToken = it },
                    label = { Text("TV Token (lấy ở tab Hệ thống trên Web PWA)") },
                    singleLine = true
                )
                if (!errorMessage.isNullOrBlank()) {
                    Spacer(Modifier.height(12.dp))
                    Text(errorMessage, color = PipoPink, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                }
                Spacer(Modifier.height(24.dp))
                Row(horizontalArrangement = Arrangement.Center) {
                    DpadFocusableCard(
                        onClick = { onConnect(serverUrl.trim(), tvToken.trim()) },
                        modifier = Modifier.focusRequester(connectFocus),
                        containerColor = PipoPink,
                        normalBorderColor = PipoPink,
                        focusBorderColor = Color(0xFFF97316),
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            "Kết nối & Bảo vệ TV",
                            color = Color.White,
                            fontSize = 18.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 36.dp, vertical = 14.dp)
                        )
                    }
                }
            }
        }
    }
}
