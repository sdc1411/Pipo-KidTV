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
import androidx.compose.foundation.verticalScroll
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
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.PinEntryRules
import com.pipo.kidtv.data.TvLicenseInfo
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

private fun softKeyToDigit(key: Key): String? = when (key) {
    Key.Zero, Key.NumPad0 -> "0"
    Key.One, Key.NumPad1 -> "1"
    Key.Two, Key.NumPad2 -> "2"
    Key.Three, Key.NumPad3 -> "3"
    Key.Four, Key.NumPad4 -> "4"
    Key.Five, Key.NumPad5 -> "5"
    Key.Six, Key.NumPad6 -> "6"
    Key.Seven, Key.NumPad7 -> "7"
    Key.Eight, Key.NumPad8 -> "8"
    Key.Nine, Key.NumPad9 -> "9"
    else -> null
}

@Composable
fun LicenseSoftScreen(
    license: TvLicenseInfo,
    online: Boolean,
    parentPinLength: Int,
    checking: Boolean = false,
    onRetry: () -> Unit,
    onEnterAdultMode: () -> Unit,
    onOpenHomeLauncher: () -> Unit,
    onVerifyParentPin: (pin: String, onResult: (ok: Boolean, lockedSec: Int, errorMsg: String?) -> Unit) -> Unit
) {
    var showPinModal by remember { mutableStateOf(false) }
    var pinBuffer by remember { mutableStateOf("") }
    var pinError by remember { mutableStateOf("") }
    var pinAttemptFailed by remember { mutableStateOf(false) }
    var pinFailCount by remember { mutableIntStateOf(0) }
    var pinCooldownSec by remember { mutableIntStateOf(0) }

    val retryFocus = remember { FocusRequester() }
    val firstPinKeyFocus = remember { FocusRequester() }

    val isSuspended = license.status.equals("suspended", ignoreCase = true)
    val badgeColor = if (isSuspended) PipoPink else PipoOrange
    val badgeBg = if (isSuspended) Color(0x20E41E66) else Color(0x24F97316)
    val badgeText = if (isSuspended) "Đang tạm khóa" else "Hết hạn sử dụng"
    val expiryDate = license.expiresAt?.take(10)?.takeIf { it.isNotBlank() }

    val explanation = license.message.ifBlank {
        if (isSuspended) {
            "Tài khoản gia đình đang tạm khóa. Chế độ khóa TV đã tạm ngừng để gia đình vẫn xem TV bình thường. Vui lòng liên hệ quản trị viên để mở lại."
        } else {
            "Gói sử dụng của gia đình đã hết hạn. Chế độ khóa TV đã tạm ngừng để không ảnh hưởng sinh hoạt gia đình."
        }
    }

    LaunchedEffect(pinCooldownSec) {
        if (pinCooldownSec > 0) {
            delay(1000L)
            pinCooldownSec -= 1
            if (pinCooldownSec == 0) {
                pinError = ""
            }
        }
    }

    LaunchedEffect(showPinModal) {
        withFrameNanos {}
        delay(80L)
        if (showPinModal) {
            runCatching { firstPinKeyFocus.requestFocus() }
        } else {
            runCatching { retryFocus.requestFocus() }
        }
    }

    val autoSubmitLen = PinEntryRules.autoSubmitLengthByCount(parentPinLength, pinAttemptFailed)
    val pinSlots = autoSubmitLen ?: PinEntryRules.MAX_LENGTH

    fun handlePinFailure(lockedSec: Int, errorMsg: String?) {
        pinBuffer = ""
        if (lockedSec > 0) {
            pinCooldownSec = lockedSec
            pinFailCount = 0
            pinError = errorMsg ?: "Nhập sai quá 5 lần. Khóa tạm ${lockedSec}s!"
            return
        }
        val nextFails = pinFailCount + 1
        if (nextFails >= 5) {
            pinFailCount = 0
            pinCooldownSec = 60
            pinError = "Nhập sai 5 lần liên tiếp. Khóa tạm 60s!"
        } else {
            pinFailCount = nextFails
            pinError = errorMsg ?: "Mã PIN không đúng! (còn ${5 - nextFails} lần thử)"
        }
    }

    fun submitPin(candidate: String) {
        if (pinCooldownSec > 0) return
        onVerifyParentPin(candidate) { ok, lockedSec, errorMsg ->
            if (ok) {
                showPinModal = false
                pinBuffer = ""
                pinError = ""
                pinFailCount = 0
                pinAttemptFailed = false
                onEnterAdultMode()
            } else {
                pinAttemptFailed = true
                handlePinFailure(lockedSec, errorMsg)
            }
        }
    }

    fun appendDigit(digit: String) {
        if (pinCooldownSec > 0) return
        if (pinBuffer.length < pinSlots) {
            pinBuffer += digit
            if (pinBuffer.length == pinSlots) {
                submitPin(pinBuffer)
            }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(24.dp),
        contentAlignment = Alignment.Center
    ) {
        Surface(
            modifier = Modifier
                .fillMaxWidth()
                .widthIn(max = 680.dp)
                .focusProperties { canFocus = !showPinModal },
            shape = RoundedCornerShape(32.dp),
            color = Color.White,
            shadowElevation = 18.dp
        ) {
            Column(
                modifier = Modifier
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 32.dp, vertical = 28.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            modifier = Modifier
                                .size(16.dp)
                                .background(PipoPink, CircleShape)
                        )
                        Spacer(Modifier.width(8.dp))
                        Text("PIPO KidTV", fontSize = 22.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Surface(shape = CircleShape, color = badgeBg) {
                            Text(
                                badgeText,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = badgeColor,
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                            )
                        }
                        Surface(
                            shape = CircleShape,
                            color = if (online) Color(0x2448B158) else Color(0x24F97316)
                        ) {
                            Text(
                                if (online) "● Online" else "● Offline",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                                color = if (online) Color(0xFF2E7D32) else Color(0xFFC2410C),
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                            )
                        }
                    }
                }

                Spacer(Modifier.height(22.dp))
                Text(
                    if (isSuspended) "⏸" else "⏳",
                    fontSize = 44.sp
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    if (isSuspended) "Tài khoản gia đình đang tạm khóa" else "Gói sử dụng đã hết hạn",
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain,
                    textAlign = TextAlign.Center
                )
                if (license.familyName.isNotBlank() || expiryDate != null) {
                    Spacer(Modifier.height(8.dp))
                    val meta = buildList {
                        if (license.familyName.isNotBlank()) add(license.familyName)
                        if (expiryDate != null) add("Hạn dùng: $expiryDate")
                    }.joinToString(" • ")
                    Text(
                        meta,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Bold,
                        color = badgeColor,
                        textAlign = TextAlign.Center
                    )
                }

                Spacer(Modifier.height(14.dp))
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = Color(0xFFF8FAFC),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        explanation,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Medium,
                        color = PipoTextMain,
                        textAlign = TextAlign.Center,
                        lineHeight = 22.sp,
                        modifier = Modifier.padding(horizontal = 20.dp, vertical = 14.dp)
                    )
                }

                Spacer(Modifier.height(8.dp))
                Text(
                    "Chế độ khóa cứng đã tự động tạm ngừng — gia đình có thể bấm về màn hình TV để xem bình thường.",
                    fontSize = 12.sp,
                    color = PipoTextMuted,
                    textAlign = TextAlign.Center
                )

                Spacer(Modifier.height(22.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterHorizontally)
                ) {
                    DpadFocusableCard(
                        enabled = !checking,
                        onClick = onRetry,
                        modifier = Modifier.focusRequester(retryFocus),
                        containerColor = if (checking) Color(0xFF94A3B8) else PipoGreen,
                        normalBorderColor = if (checking) Color(0xFF94A3B8) else PipoGreen,
                        focusBorderColor = PipoOrange,
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            if (checking) "Đang kiểm tra..." else "🔄 Kiểm tra lại",
                            color = Color.White,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 12.dp)
                        )
                    }

                    if (license.canUnlockWithPin) {
                        DpadFocusableCard(
                            onClick = {
                                pinBuffer = ""
                                pinError = ""
                                showPinModal = true
                            },
                            containerColor = Color(0xFFFCE7F3),
                            normalBorderColor = PipoPink,
                            focusBorderColor = PipoOrange,
                            cornerRadius = 18.dp
                        ) {
                            Text(
                                "🔐 Nhập PIN Bố Mẹ",
                                color = PipoPink,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.ExtraBold,
                                modifier = Modifier.padding(horizontal = 18.dp, vertical = 12.dp)
                            )
                        }
                    }

                    DpadFocusableCard(
                        onClick = onOpenHomeLauncher,
                        containerColor = Color(0xFFF1F5F9),
                        normalBorderColor = PipoBorder,
                        focusBorderColor = PipoOrange,
                        cornerRadius = 18.dp
                    ) {
                        Text(
                            "🏠 Về màn hình TV",
                            color = PipoTextMain,
                            fontSize = 15.sp,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 12.dp)
                        )
                    }
                }
            }
        }

        if (showPinModal) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A))
                    .onPreviewKeyEvent { ev ->
                        if (ev.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                        val digit = softKeyToDigit(ev.key)
                        when {
                            digit != null -> {
                                appendDigit(digit)
                                true
                            }
                            ev.key == Key.Backspace || ev.key == Key.Delete -> {
                                if (pinBuffer.isNotEmpty()) pinBuffer = pinBuffer.dropLast(1)
                                true
                            }
                            ev.key == Key.Back || ev.key == Key.Escape -> {
                                showPinModal = false
                                true
                            }
                            else -> false
                        }
                    },
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    modifier = Modifier.width(400.dp),
                    shape = RoundedCornerShape(28.dp),
                    color = Color.White,
                    shadowElevation = 20.dp
                ) {
                    Column(
                        modifier = Modifier.padding(28.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text("🔐 Nhập mã PIN Bố Mẹ", fontSize = 22.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        Spacer(Modifier.height(14.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            repeat(pinSlots) { idx ->
                                Surface(
                                    modifier = Modifier.size(if (pinSlots > 4) 44.dp else 50.dp),
                                    shape = RoundedCornerShape(14.dp),
                                    color = if (idx < pinBuffer.length) Color(0xFFFCE7F3) else Color(0xFFF8FAFC)
                                ) {
                                    Box(contentAlignment = Alignment.Center) {
                                        Text(
                                            if (idx < pinBuffer.length) "●" else "",
                                            fontSize = 22.sp,
                                            color = PipoPink
                                        )
                                    }
                                }
                            }
                        }
                        if (pinCooldownSec > 0) {
                            Spacer(Modifier.height(8.dp))
                            Text(
                                "🔒 Tạm khóa nhập PIN còn ${pinCooldownSec}s",
                                color = PipoPink,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold
                            )
                        } else if (pinError.isNotEmpty()) {
                            Spacer(Modifier.height(8.dp))
                            Text(pinError, color = PipoPink, fontSize = 14.sp, fontWeight = FontWeight.Bold)
                        }
                        Spacer(Modifier.height(18.dp))
                        if (autoSubmitLen == null) {
                            DpadFocusableCard(
                                enabled = pinCooldownSec == 0,
                                onClick = { if (pinBuffer.length >= 4) submitPin(pinBuffer) },
                                modifier = Modifier.size(width = 296.dp, height = 44.dp),
                                containerColor = if (pinBuffer.length >= 4) PipoGreen else Color(0xFFCBD5E1),
                                normalBorderColor = PipoBorder,
                                cornerRadius = 14.dp
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Text("✓ OK (PIN 4–6 số)", fontSize = 16.sp, fontWeight = FontWeight.ExtraBold, color = Color.White)
                                }
                            }
                            Spacer(Modifier.height(6.dp))
                        }
                        val keys = listOf(
                            listOf("1", "2", "3"),
                            listOf("4", "5", "6"),
                            listOf("7", "8", "9"),
                            listOf("Đóng", "0", "⌫")
                        )
                        keys.forEachIndexed { rIdx, row ->
                            Row(
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                                modifier = Modifier.padding(vertical = 4.dp)
                            ) {
                                row.forEachIndexed { cIdx, k ->
                                    val keyMod = if (rIdx == 0 && cIdx == 0) {
                                        Modifier
                                            .size(width = 92.dp, height = 52.dp)
                                            .focusRequester(firstPinKeyFocus)
                                    } else {
                                        Modifier.size(width = 92.dp, height = 52.dp)
                                    }
                                    DpadFocusableCard(
                                        enabled = k == "Đóng" || pinCooldownSec == 0,
                                        onClick = {
                                            when (k) {
                                                "Đóng" -> showPinModal = false
                                                "⌫" -> if (pinBuffer.isNotEmpty()) pinBuffer = pinBuffer.dropLast(1)
                                                else -> appendDigit(k)
                                            }
                                        },
                                        modifier = keyMod,
                                        containerColor = if (k == "Đóng" || k == "⌫") Color(0xFFF1F5F9) else Color(0xFFF8FAFC),
                                        normalBorderColor = PipoBorder,
                                        cornerRadius = 14.dp
                                    ) {
                                        Box(contentAlignment = Alignment.Center) {
                                            Text(k, fontSize = 18.sp, fontWeight = FontWeight.ExtraBold, color = PipoTextMain)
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
}
