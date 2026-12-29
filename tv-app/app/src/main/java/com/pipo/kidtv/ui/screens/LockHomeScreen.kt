package com.pipo.kidtv.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.AppUpdateInfo
import com.pipo.kidtv.data.PinEntryRules
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.ui.components.ChildAvatarView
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
import com.pipo.kidtv.ui.theme.parseColorSafe
import kotlinx.coroutines.delay
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private fun keyToDigit(key: Key): String? = when (key) {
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
fun LockHomeScreen(
    profiles: List<TvProfile>,
    online: Boolean,
    parentPinLength: Int,
    serverBaseUrl: String = "",
    tvToken: String = "",
    availableUpdate: AppUpdateInfo? = null,
    updateProgress: String? = null,
    onStartUpdate: () -> Unit = {},
    onEnterAdultMode: () -> Unit = {},
    onSelectProfile: (TvProfile) -> Unit,
    onStartStudyQuiz: (TvProfile) -> Unit = onSelectProfile,
    onOpenRewardStore: (TvProfile) -> Unit = {},
    onVerifyChildPin: (profile: TvProfile, pin: String, onResult: (ok: Boolean, lockedSec: Int, errorMsg: String?) -> Unit) -> Unit = { profile, pin, cb ->
        val ok = pin == profile.childPin
        cb(ok, 0, if (ok) null else "PIN riêng của ${profile.name} chưa đúng!")
    },
    onVerifyParentPin: (pin: String, onResult: (ok: Boolean, lockedSec: Int, errorMsg: String?) -> Unit) -> Unit
) {
    var showParentPinModal by remember { mutableStateOf(false) }
    var pendingOtaAfterPin by remember { mutableStateOf(false) }
    var childPinTarget by remember { mutableStateOf<TvProfile?>(null) }
    var actionTarget by remember { mutableStateOf<TvProfile?>(null) }
    var pinBuffer by remember { mutableStateOf("") }
    var pinError by remember { mutableStateOf("") }
    var parentAttemptFailed by remember { mutableStateOf(false) }
    var childAttemptFailed by remember { mutableStateOf(false) }
    var pinFailCount by remember { mutableIntStateOf(0) }
    var pinCooldownSec by remember { mutableIntStateOf(0) }
    val anyPinModal = showParentPinModal || childPinTarget != null
    val anyModal = anyPinModal || actionTarget != null
    val actionFocus = remember { FocusRequester() }

    LaunchedEffect(pinCooldownSec) {
        if (pinCooldownSec > 0) {
            delay(1000L)
            pinCooldownSec -= 1
            if (pinCooldownSec == 0) {
                pinError = ""
            }
        }
    }

    val firstProfileFocus = remember { FocusRequester() }
    val firstPinKeyFocus = remember { FocusRequester() }

    var nowMs by remember { mutableStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(30_000L)
        }
    }

    val timeStr = remember(nowMs) { SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(nowMs)) }
    val hour = remember(nowMs) {
        SimpleDateFormat("H", Locale.getDefault()).format(Date(nowMs)).toIntOrNull() ?: 12
    }
    val greeting = when {
        hour < 12 -> "Chào buổi sáng!"
        hour < 18 -> "Chào buổi chiều!"
        else -> "Chào buổi tối!"
    }

    // Automatically place D-pad focus on the first profile card when screen opens or modal closes
    LaunchedEffect(profiles.size, anyModal) {
        if (!anyModal && profiles.isNotEmpty()) {
            withFrameNanos {}
            delay(100L)
            runCatching { firstProfileFocus.requestFocus() }
        }
    }

    LaunchedEffect(actionTarget) {
        if (actionTarget != null) {
            withFrameNanos {}
            delay(80L)
            runCatching { actionFocus.requestFocus() }
        }
    }

    // Automatically place D-pad focus on key "1" when PIN modal opens
    LaunchedEffect(anyPinModal) {
        if (anyPinModal) {
            withFrameNanos {}
            delay(80L)
            runCatching { firstPinKeyFocus.requestFocus() }
        }
    }

    fun handlePinFailure(defaultMsg: String, lockedSec: Int, errorMsg: String?) {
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
            pinError = errorMsg ?: "$defaultMsg (còn ${5 - nextFails} lần thử)"
        }
    }

    fun submitPinCandidate(candidate: String) {
        if (pinCooldownSec > 0) return
        val childTarget = childPinTarget
        if (childTarget != null) {
            onVerifyChildPin(childTarget, candidate) { ok, lockedSec, errorMsg ->
                if (ok) {
                    childPinTarget = null
                    pinBuffer = ""
                    pinError = ""
                    pinFailCount = 0
                    childAttemptFailed = false
                    actionTarget = childTarget
                } else {
                    childAttemptFailed = true
                    handlePinFailure("PIN riêng của ${childTarget.name} chưa đúng!", lockedSec, errorMsg)
                }
            }
        } else {
            onVerifyParentPin(candidate) { ok, lockedSec, errorMsg ->
                if (ok) {
                    val runOta = pendingOtaAfterPin
                    pendingOtaAfterPin = false
                    showParentPinModal = false
                    pinBuffer = ""
                    pinError = ""
                    pinFailCount = 0
                    parentAttemptFailed = false
                    if (runOta) {
                        onStartUpdate()
                    } else {
                        onEnterAdultMode()
                    }
                } else {
                    parentAttemptFailed = true
                    handlePinFailure("Mã PIN không đúng!", lockedSec, errorMsg)
                }
            }
        }
    }

    val autoSubmitLen = childPinTarget?.let { target ->
        val expectedLen = if (target.childPinLength > 0) target.childPinLength else target.childPin.length
        PinEntryRules.autoSubmitLengthByCount(expectedLen, childAttemptFailed)
    } ?: PinEntryRules.autoSubmitLengthByCount(parentPinLength, parentAttemptFailed)
    val pinSlots = autoSubmitLen ?: PinEntryRules.MAX_LENGTH

    fun appendPinDigit(digit: String) {
        if (pinCooldownSec > 0) return
        if (pinBuffer.length < pinSlots) {
            pinBuffer += digit
            if (pinBuffer.length == pinSlots) {
                submitPinCandidate(pinBuffer)
            }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(horizontal = 36.dp, vertical = 20.dp)
    ) {
        // Main background content (disabled from receiving focus when PIN modal is open)
        Column(
            modifier = Modifier
                .fillMaxSize()
                .focusProperties { canFocus = !anyModal },
            verticalArrangement = Arrangement.SpaceBetween
        ) {
            // Top Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Surface(shape = CircleShape, color = Color.White, shadowElevation = 4.dp) {
                        Row(
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 10.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Box(modifier = Modifier.size(14.dp).background(PipoPink, CircleShape))
                            Spacer(Modifier.width(8.dp))
                            Text("PIPO KidTV", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        }
                    }
                    Surface(
                        shape = CircleShape,
                        color = if (online) Color(0x2448B158) else Color(0x24F97316)
                    ) {
                        Text(
                            if (online) "● Đã kết nối LXC" else "● Chế độ offline",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Bold,
                            color = if (online) Color(0xFF2E7D32) else Color(0xFFC2410C),
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)
                        )
                    }
                    if (!updateProgress.isNullOrBlank()) {
                        Surface(shape = CircleShape, color = Color(0xFFE0F2FE)) {
                            Text(
                                "⬇ $updateProgress",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF0369A1),
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)
                            )
                        }
                    } else if (availableUpdate != null) {
                        DpadFocusableCard(
                            onClick = {
                                childPinTarget = null
                                pendingOtaAfterPin = true
                                pinBuffer = ""
                                pinError = ""
                                showParentPinModal = true
                            },
                            containerColor = Color(0xFFE0F2FE),
                            normalBorderColor = Color(0xFF38BDF8),
                            cornerRadius = 999.dp
                        ) {
                            Text(
                                "⬇ Cập nhật v${availableUpdate.versionName}",
                                fontSize = 13.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = Color(0xFF0369A1),
                                modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)
                            )
                        }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                    Text(timeStr, fontSize = 28.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                    DpadFocusableCard(
                        onClick = {
                            childPinTarget = null
                            pendingOtaAfterPin = false
                            pinBuffer = ""
                            pinError = ""
                            showParentPinModal = true
                        },
                        cornerRadius = 999.dp,
                        normalBorderColor = PipoBorder
                    ) {
                        Text(
                            "🔐 Bố Mẹ (PIN)",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = PipoTextMain,
                            modifier = Modifier.padding(horizontal = 20.dp, vertical = 10.dp)
                        )
                    }
                }
            }

            // Center Greeting + Profile Cards
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Text(
                    "$greeting Chọn tên của con để mở TV nhé",
                    fontSize = 28.sp,
                    fontWeight = FontWeight.Black,
                    color = PipoTextMain,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
                Spacer(Modifier.height(4.dp))
                Text(
                    "Dùng phím mũi tên trên remote để chọn hồ sơ và nhấn OK",
                    fontSize = 15.sp,
                    color = PipoTextMuted
                )
                Spacer(Modifier.height(16.dp))

                val cardWidth = when {
                    profiles.size <= 2 -> 276.dp
                    profiles.size == 3 -> 252.dp
                    else -> 240.dp
                }
                val cardGap = when {
                    profiles.size <= 2 -> 28.dp
                    profiles.size == 3 -> 20.dp
                    else -> 16.dp
                }

                @Composable
                fun ProfileCardItem(index: Int, profile: TvProfile, fillHeight: Boolean) {
                    val accent = parseColorSafe(profile.colorHex, PipoPink)
                    val soft = parseColorSafe(profile.bgSoftHex, Color(0xFFFCE7F3))
                    val modeText = when {
                        !profile.requireQuizToUnlock -> "Mở TV trực tiếp (không cần làm bài)"
                        profile.unlockMode == "session" -> "Làm ${profile.questionsToUnlock} câu → ${profile.sessionDurationMin} phút"
                        else -> "Làm ${profile.questionsToUnlock} câu đầu ngày"
                    }
                    var isCardFocused by remember { mutableStateOf(false) }

                    val cardMod = Modifier
                        .width(cardWidth)
                        .let { if (fillHeight) it.fillMaxHeight() else it }
                        .let { if (index == 0) it.focusRequester(firstProfileFocus) else it }

                    DpadFocusableCard(
                        onClick = {
                            if (
                                profile.childPinEnabled &&
                                (profile.childPinSet || profile.childPinHash.isNotEmpty() || profile.childPin.isNotEmpty())
                            ) {
                                showParentPinModal = false
                                actionTarget = null
                                childPinTarget = profile
                                childAttemptFailed = false
                                pinBuffer = ""
                                pinError = ""
                            } else {
                                actionTarget = profile
                            }
                        },
                        modifier = cardMod,
                        cornerRadius = 26.dp,
                        onFocusStateChanged = { isCardFocused = it }
                    ) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .let { if (fillHeight) it.fillMaxHeight() else it }
                                .padding(horizontal = 18.dp, vertical = 16.dp),
                            horizontalAlignment = Alignment.CenterHorizontally
                        ) {
                            ChildAvatarView(
                                emoji = profile.avatar,
                                avatarUrl = profile.avatarUrl,
                                serverBaseUrl = serverBaseUrl,
                                tvToken = tvToken,
                                bgColor = soft,
                                size = 72.dp,
                                emojiFontSize = 38.sp,
                                contentDescription = profile.name
                            )
                            Spacer(Modifier.height(8.dp))
                            Text(
                                profile.name,
                                fontSize = 22.sp,
                                fontWeight = FontWeight.Black,
                                color = PipoTextMain,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            val gradeLabel = if (profile.quizGrades.size > 1) {
                                val nums = profile.quizGrades.mapNotNull { Regex("\\d+").find(it)?.value }.joinToString(", ")
                                "${profile.grade} • Đề lớp $nums"
                            } else {
                                profile.grade
                            }
                            Text(
                                gradeLabel,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Bold,
                                color = accent,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Spacer(Modifier.height(8.dp))
                            Surface(
                                shape = RoundedCornerShape(12.dp),
                                color = if (isCardFocused) Color.White else Color(0xFFF8FAFC)
                            ) {
                                Text(
                                    "Còn ${profile.todayRemainingMin}/${profile.todayLimitMin} phút",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = PipoGreen,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                                )
                            }
                            Spacer(Modifier.height(6.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Text("⭐ ${profile.stars}", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = Color(0xFFB45309))
                                Text("•", color = PipoTextMuted)
                                Text("🔥 ${profile.streak} ngày", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = PipoOrange)
                            }
                            Spacer(Modifier.height(5.dp))
                            if (profile.pinnedExamPacks.isNotEmpty()) {
                                val pinLabel = if (profile.pinnedExamPacks.size > 1) {
                                    "📌 Ôn: ${profile.pinnedExamPacks.first()} (+${profile.pinnedExamPacks.size - 1})"
                                } else {
                                    "📌 Ôn: ${profile.pinnedExamPacks.first()}"
                                }
                                Surface(
                                    shape = CircleShape,
                                    color = Color(0xFFFFEDD5)
                                ) {
                                    Text(
                                        pinLabel,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = Color(0xFFC2410C),
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp)
                                    )
                                }
                                Spacer(Modifier.height(4.dp))
                            }
                            Text(
                                modeText,
                                fontSize = 12.sp,
                                color = PipoTextMuted,
                                textAlign = TextAlign.Center,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis
                            )
                            if (fillHeight) {
                                Spacer(Modifier.weight(1f))
                                Spacer(Modifier.height(8.dp))
                            } else {
                                Spacer(Modifier.height(8.dp))
                            }
                            Surface(
                                shape = CircleShape,
                                color = if (isCardFocused) PipoPink else Color.Transparent
                            ) {
                                Text(
                                    if (isCardFocused) "▶ Đang chọn • Nhấn OK" else " ",
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = Color.White,
                                    maxLines = 1,
                                    softWrap = false,
                                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 3.dp)
                                )
                            }
                        }
                    }
                }

                if (profiles.size >= 4) {
                    LazyRow(
                        horizontalArrangement = Arrangement.spacedBy(cardGap),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 14.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        itemsIndexed(profiles, key = { _, p -> p.id }) { index, profile ->
                            ProfileCardItem(index, profile, fillHeight = false)
                        }
                    }
                } else {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(cardGap),
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .height(IntrinsicSize.Max)
                            .padding(vertical = 8.dp)
                    ) {
                        profiles.forEachIndexed { index, profile ->
                            ProfileCardItem(index, profile, fillHeight = true)
                        }
                    }
                }
            }

            // Footer
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    "🛡️ Chế độ bảo vệ đang bật • Cài đặt & CH Play đã khóa",
                    fontSize = 14.sp,
                    color = PipoTextMuted
                )
                Text("Chọn tên con → chọn ‘Làm bài tích sao’ nếu chỉ muốn học kiếm sao, không xem TV", fontSize = 13.sp, color = PipoTextMuted)
            }
        }

        // 3-Choice Action Picker Modal after selecting a child
        val target = actionTarget
        if (target != null && !anyPinModal) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A)),
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    modifier = Modifier.width(740.dp),
                    shape = RoundedCornerShape(30.dp),
                    color = Color.White,
                    shadowElevation = 22.dp
                ) {
                    Column(
                        modifier = Modifier.padding(28.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp)
                        ) {
                            ChildAvatarView(
                                emoji = target.avatar,
                                avatarUrl = target.avatarUrl,
                                serverBaseUrl = serverBaseUrl,
                                tvToken = tvToken,
                                bgColor = parseColorSafe(target.bgSoftHex, Color(0xFFFCE7F3)),
                                size = 54.dp,
                                emojiFontSize = 28.sp,
                                contentDescription = target.name
                            )
                            Column {
                                Text("${target.name} muốn làm gì?", fontSize = 24.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                Text(
                                    "Đang có ⭐ ${target.stars} sao • Quỹ TV còn ${target.todayRemainingMin}/${target.todayLimitMin} phút",
                                    fontSize = 14.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = PipoTextMuted
                                )
                            }
                        }
                        Spacer(Modifier.height(20.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(14.dp)
                        ) {
                            DpadFocusableCard(
                                onClick = {
                                    val chosen = target
                                    actionTarget = null
                                    onSelectProfile(chosen)
                                },
                                modifier = Modifier.weight(1f),
                                containerColor = Color(0xFFF0FDF4),
                                normalBorderColor = Color(0xFF86EFAC),
                                cornerRadius = 22.dp
                            ) {
                                Column(
                                    modifier = Modifier.fillMaxWidth().padding(18.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally
                                ) {
                                    Text("📺", fontSize = 36.sp)
                                    Spacer(Modifier.height(6.dp))
                                    Text("Xem TV", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                    Spacer(Modifier.height(4.dp))
                                    Text(
                                        "Mở TV theo luật hiện tại",
                                        fontSize = 12.sp,
                                        color = PipoTextMuted,
                                        textAlign = TextAlign.Center
                                    )
                                }
                            }
                            DpadFocusableCard(
                                onClick = {
                                    val chosen = target
                                    actionTarget = null
                                    onStartStudyQuiz(chosen)
                                },
                                modifier = Modifier.weight(1.08f).focusRequester(actionFocus),
                                containerColor = Color(0xFFFFF7ED),
                                normalBorderColor = PipoOrange,
                                cornerRadius = 22.dp
                            ) {
                                Column(
                                    modifier = Modifier.fillMaxWidth().padding(18.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally
                                ) {
                                    Surface(shape = CircleShape, color = PipoOrange) {
                                        Text(
                                            "Không mở TV",
                                            color = Color.White,
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.Black,
                                            modifier = Modifier.padding(horizontal = 10.dp, vertical = 3.dp)
                                        )
                                    }
                                    Spacer(Modifier.height(4.dp))
                                    Text("📝", fontSize = 34.sp)
                                    Spacer(Modifier.height(4.dp))
                                    Text("Làm bài tích sao", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                    Spacer(Modifier.height(4.dp))
                                    Text(
                                        "Đúng +5⭐ · Sai −1⭐ · Bù +2⭐",
                                        fontSize = 12.sp,
                                        color = Color(0xFF9A3412),
                                        textAlign = TextAlign.Center
                                    )
                                }
                            }
                            DpadFocusableCard(
                                onClick = {
                                    val chosen = target
                                    actionTarget = null
                                    onOpenRewardStore(chosen)
                                },
                                modifier = Modifier.weight(1f),
                                containerColor = Color(0xFFFFF5F8),
                                normalBorderColor = Color(0xFFF9A8D4),
                                cornerRadius = 22.dp
                            ) {
                                Column(
                                    modifier = Modifier.fillMaxWidth().padding(18.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally
                                ) {
                                    Text("🎁", fontSize = 36.sp)
                                    Spacer(Modifier.height(6.dp))
                                    Text("Cửa hàng quà", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                    Spacer(Modifier.height(4.dp))
                                    Text(
                                        "Đổi quà & +phút xem TV",
                                        fontSize = 12.sp,
                                        color = PipoTextMuted,
                                        textAlign = TextAlign.Center
                                    )
                                }
                            }
                        }
                        Spacer(Modifier.height(18.dp))
                        DpadFocusableCard(
                            onClick = { actionTarget = null },
                            containerColor = Color(0xFFF1F5F9),
                            normalBorderColor = PipoBorder,
                            cornerRadius = 999.dp
                        ) {
                            Text(
                                "← Quay lại chọn bé khác",
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold,
                                color = PipoTextMain,
                                modifier = Modifier.padding(horizontal = 22.dp, vertical = 10.dp)
                            )
                        }
                    }
                }
            }
        }

        // Parent or Child PIN Modal (supports D-pad AND physical numeric remote keys 0-9 / Back / Delete)
        if (anyPinModal) {
            val modalTitle = when {
                childPinTarget != null -> "🔑 PIN riêng của ${childPinTarget!!.name}"
                pendingOtaAfterPin -> "⬇ PIN Bố Mẹ để cập nhật"
                else -> "🔐 Nhập mã PIN Bố Mẹ"
            }
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A))
                    .onPreviewKeyEvent { ev ->
                        if (ev.type != KeyEventType.KeyDown) return@onPreviewKeyEvent false
                        val digit = keyToDigit(ev.key)
                        when {
                            digit != null -> {
                                appendPinDigit(digit)
                                true
                            }
                            ev.key == Key.Backspace || ev.key == Key.Delete -> {
                                if (pinBuffer.isNotEmpty()) pinBuffer = pinBuffer.dropLast(1)
                                true
                            }
                            ev.key == Key.Back || ev.key == Key.Escape -> {
                                showParentPinModal = false
                                pendingOtaAfterPin = false
                                childPinTarget = null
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
                        Text(modalTitle, fontSize = 22.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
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
                                onClick = { if (pinBuffer.length >= 4) submitPinCandidate(pinBuffer) },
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
                                                "Đóng" -> {
                                                    showParentPinModal = false
                                                    pendingOtaAfterPin = false
                                                    childPinTarget = null
                                                }
                                                "⌫" -> if (pinBuffer.isNotEmpty()) pinBuffer = pinBuffer.dropLast(1)
                                                else -> appendPinDigit(k)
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
