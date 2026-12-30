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
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.LocalStore
import com.pipo.kidtv.ui.components.DpadFocusableCard
import com.pipo.kidtv.ui.theme.PipoBorder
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
    pairing: Boolean = false,
    onPairByCode: (url: String, code: String) -> Unit = { _, _ -> },
    onConnect: (url: String, token: String) -> Unit
) {
    var mode by remember { mutableStateOf("code") } // code | token
    var serverUrl by remember { mutableStateOf(initialUrl.ifBlank { LocalStore.DEFAULT_SERVER_URL }) }
    var pairCode by remember { mutableStateOf("") }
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
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(20.dp),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .widthIn(max = 620.dp),
            shape = RoundedCornerShape(32.dp),
            color = Color.White,
            shadowElevation = 18.dp
        ) {
            Column(
                modifier = Modifier
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 28.dp, vertical = 28.dp),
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
                Spacer(Modifier.height(6.dp))
                Text(
                    "Ghép đôi thiết bị Android (TV / Điện thoại / Tablet)",
                    fontSize = 14.sp,
                    color = PipoTextMuted,
                    textAlign = TextAlign.Center
                )
                Spacer(Modifier.height(18.dp))

                // Mode Switcher: 6-digit pairing code (default) vs Long Token
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    DpadFocusableCard(
                        onClick = { mode = "code" },
                        containerColor = if (mode == "code") Color(0xFFFCE7F3) else Color(0xFFF8FAFC),
                        normalBorderColor = if (mode == "code") PipoPink else PipoBorder,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "🔑 Mã 6 số",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = if (mode == "code") PipoPink else PipoTextMain,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 9.dp)
                        )
                    }
                    DpadFocusableCard(
                        onClick = { mode = "token" },
                        containerColor = if (mode == "token") Color(0xFFFCE7F3) else Color(0xFFF8FAFC),
                        normalBorderColor = if (mode == "token") PipoPink else PipoBorder,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "🔐 Token dài",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = if (mode == "token") PipoPink else PipoTextMain,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 9.dp)
                        )
                    }
                }

                Spacer(Modifier.height(18.dp))
                OutlinedTextField(
                    modifier = Modifier.fillMaxWidth(),
                    value = serverUrl,
                    onValueChange = { serverUrl = it },
                    label = { Text("Địa chỉ Server (HTTP / HTTPS)") },
                    singleLine = true
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    "Mặc định dùng máy chủ công khai https://kidtv.pipotools.io.vn. Thiết bị trong nhà có thể nhập IP LAN thủ công (VD: http://192.168.1.22:8091).",
                    fontSize = 12.sp,
                    color = PipoTextMuted,
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(14.dp))
                if (mode == "code") {
                    OutlinedTextField(
                        modifier = Modifier.fillMaxWidth(),
                        value = pairCode,
                        onValueChange = { raw -> pairCode = raw.filter(Char::isDigit).take(6) },
                        label = { Text("Mã ghép nối 6 số (Web PWA → Hệ thống → Mã 6 số)") },
                        placeholder = { Text("VD: 482913") },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        singleLine = true
                    )
                } else {
                    OutlinedTextField(
                        modifier = Modifier.fillMaxWidth(),
                        value = tvToken,
                        onValueChange = { tvToken = it },
                        label = { Text("Device / TV Token (tab Hệ thống trên Web PWA)") },
                        singleLine = true
                    )
                }
                if (!errorMessage.isNullOrBlank()) {
                    Spacer(Modifier.height(12.dp))
                    Text(
                        errorMessage,
                        color = PipoPink,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        textAlign = TextAlign.Center
                    )
                }
                Spacer(Modifier.height(22.dp))
                Row(horizontalArrangement = Arrangement.Center) {
                    DpadFocusableCard(
                        enabled = !pairing,
                        onClick = {
                            if (mode == "code") {
                                onPairByCode(serverUrl.trim(), pairCode.trim())
                            } else {
                                onConnect(serverUrl.trim(), tvToken.trim())
                            }
                        },
                        modifier = Modifier.focusRequester(connectFocus),
                        containerColor = if (pairing) Color(0xFF94A3B8) else PipoPink,
                        normalBorderColor = if (pairing) Color(0xFF94A3B8) else PipoPink,
                        focusBorderColor = Color(0xFFF97316),
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            when {
                                pairing -> "Đang ghép nối..."
                                mode == "code" -> "Kết nối bằng mã 6 số"
                                else -> "Kết nối & Bảo vệ thiết bị"
                            },
                            color = Color.White,
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Black,
                            modifier = Modifier.padding(horizontal = 32.dp, vertical = 14.dp)
                        )
                    }
                }
            }
        }
    }
}
