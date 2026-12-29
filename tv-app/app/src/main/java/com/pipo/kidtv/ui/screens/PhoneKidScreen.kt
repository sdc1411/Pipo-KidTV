package com.pipo.kidtv.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.RewardItem
import com.pipo.kidtv.data.RewardRedemption
import com.pipo.kidtv.data.TvProfile
import com.pipo.kidtv.data.TvSubject
import com.pipo.kidtv.ui.components.ChildAvatarView
import com.pipo.kidtv.ui.theme.PipoBlue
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

@Composable
fun PhoneKidScreen(
    profiles: List<TvProfile>,
    activeProfile: TvProfile?,
    subjects: List<TvSubject>,
    rewards: List<RewardItem>,
    redemptions: List<RewardRedemption>,
    online: Boolean,
    studyOnlyMode: Boolean,
    serverBaseUrl: String,
    tvToken: String,
    noticeMessage: String? = null,
    onSelectChild: (TvProfile) -> Unit,
    onStartStudyQuiz: (profile: TvProfile, subjectId: String?) -> Unit,
    onOpenWatchTv: (TvProfile) -> Unit,
    onRedeemReward: (profile: TvProfile, item: RewardItem) -> Unit,
    onToggleStudyOnlyMode: (Boolean) -> Unit,
    onVerifyParentPin: (pin: String, onResult: (ok: Boolean, errorMsg: String?) -> Unit) -> Unit
) {
    val profile = activeProfile ?: profiles.firstOrNull()
    var tab by remember { mutableStateOf("home") } // home | store
    var storeTab by remember { mutableStateOf("catalog") } // catalog | my_gifts
    var selectedSubjectId by remember { mutableStateOf<String?>(null) }
    var confirmItem by remember { mutableStateOf<RewardItem?>(null) }
    var showModePinModal by remember { mutableStateOf(false) }
    var pinText by remember { mutableStateOf("") }
    var pinError by remember { mutableStateOf("") }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
    ) {
        if (profile == null) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text(
                    "Đang tải hồ sơ bé từ server...",
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Bold,
                    color = PipoTextMuted
                )
            }
            return@Box
        }

        val eligibleRewards = remember(rewards, profile.id) {
            rewards.filter { it.enabled && (it.childId.isBlank() || it.childId == profile.id) }
        }
        val myRedemptions = remember(redemptions, profile.id) {
            redemptions.filter { it.childId == profile.id }
        }
        val pendingCount = remember(myRedemptions) { myRedemptions.count { it.status == "pending" } }
        val goal = remember(eligibleRewards, profile.stars) {
            eligibleRewards.sortedBy { it.starCost }.firstOrNull { it.starCost > profile.stars }
                ?: eligibleRewards.maxByOrNull { it.starCost }
        }

        Column(modifier = Modifier.fillMaxSize()) {
            // Top bar
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Box(modifier = Modifier.size(11.dp).background(PipoPink, CircleShape))
                    Text("PIPO KidTV", fontSize = 16.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Surface(
                        shape = CircleShape,
                        color = if (online) Color(0x2248B158) else Color(0x22F97316)
                    ) {
                        Text(
                            if (online) "● Online" else "● Offline",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = if (online) Color(0xFF166534) else Color(0xFFC2410C),
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                        )
                    }
                    Surface(
                        shape = CircleShape,
                        color = Color.White,
                        shadowElevation = 2.dp,
                        modifier = Modifier.clickable {
                            val idx = profiles.indexOfFirst { it.id == profile.id }
                            val next = profiles[(idx + 1) % profiles.size]
                            onSelectChild(next)
                        }
                    ) {
                        Row(
                            modifier = Modifier.padding(start = 4.dp, end = 10.dp, top = 3.dp, bottom = 3.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            ChildAvatarView(
                                emoji = profile.avatar,
                                avatarUrl = profile.avatarUrl,
                                serverBaseUrl = serverBaseUrl,
                                tvToken = tvToken,
                                bgColor = parseColorSafe(profile.bgSoftHex, Color(0xFFFCE7F3)),
                                size = 24.dp,
                                emojiFontSize = 13.sp,
                                contentDescription = profile.name
                            )
                            Text(profile.name, fontSize = 12.sp, fontWeight = FontWeight.ExtraBold, color = PipoTextMain)
                        }
                    }
                }
            }

            if (!noticeMessage.isNullOrBlank()) {
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = Color(0xFFDCFCE7),
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 2.dp)
                ) {
                    Text(
                        noticeMessage,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.ExtraBold,
                        color = Color(0xFF166534),
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)
                    )
                }
            }

            // Content body
            Column(
                modifier = Modifier
                    .weight(1f)
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                if (tab == "home") {
                    // Hero Star Wallet
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(24.dp))
                            .background(Brush.linearGradient(listOf(PipoPink, PipoOrange)))
                            .padding(18.dp)
                    ) {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.Top
                            ) {
                                Column {
                                    Text(
                                        "Ví sao của ${profile.name} (${profile.grade})",
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = Color.White.copy(alpha = 0.92f)
                                    )
                                    Text(
                                        "⭐ ${profile.stars}",
                                        fontSize = 34.sp,
                                        fontWeight = FontWeight.Black,
                                        color = Color.White
                                    )
                                }
                                Surface(shape = CircleShape, color = Color.White.copy(alpha = 0.22f)) {
                                    Text(
                                        "🔥 ${profile.streak} ngày",
                                        fontSize = 12.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = Color.White,
                                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                                    )
                                }
                            }
                            if (goal != null) {
                                val pct = (profile.stars.toFloat() / goal.starCost.coerceAtLeast(1)).coerceIn(0f, 1f)
                                val remain = (goal.starCost - profile.stars).coerceAtLeast(0)
                                Surface(shape = RoundedCornerShape(14.dp), color = Color.White.copy(alpha = 0.18f)) {
                                    Column(modifier = Modifier.padding(10.dp)) {
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.SpaceBetween
                                        ) {
                                            Text(
                                                "Mục tiêu: ${goal.icon} ${goal.title}",
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = Color.White,
                                                maxLines = 1,
                                                overflow = TextOverflow.Ellipsis,
                                                modifier = Modifier.weight(1f)
                                            )
                                            Text(
                                                "${profile.stars}/${goal.starCost} ⭐",
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.Black,
                                                color = Color.White
                                            )
                                        }
                                        Spacer(Modifier.height(6.dp))
                                        Box(
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .height(7.dp)
                                                .background(Color.White.copy(alpha = 0.3f), CircleShape)
                                        ) {
                                            Box(
                                                modifier = Modifier
                                                    .fillMaxWidth(pct)
                                                    .height(7.dp)
                                                    .background(Color(0xFFFEF08A), CircleShape)
                                            )
                                        }
                                        Spacer(Modifier.height(4.dp))
                                        Text(
                                            if (remain > 0) "Còn thiếu $remain ⭐ nữa!" else "Đủ sao rồi! Bấm Đổi quà ngay!",
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = Color.White
                                        )
                                    }
                                }
                            }
                        }
                    }

                    // Optional device lock quota card (only visible when NOT in study-only mode)
                    if (!studyOnlyMode) {
                        Surface(
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(20.dp),
                            color = Color(0xFFF0FDF4)
                        ) {
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(horizontal = 14.dp, vertical = 12.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Column {
                                    Text(
                                        "⏱️ QUỸ GIẢI TRÍ CHUNG (TV + ĐT)",
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = Color(0xFF166534)
                                    )
                                    Text(
                                        "Còn ${profile.todayRemainingMin}/${profile.todayLimitMin} phút hôm nay",
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.Black,
                                        color = Color(0xFF14532D)
                                    )
                                }
                                Button(
                                    onClick = { onOpenWatchTv(profile) },
                                    colors = ButtonDefaults.buttonColors(containerColor = PipoGreen),
                                    shape = RoundedCornerShape(12.dp)
                                ) {
                                    Text("▶ Mở app", fontSize = 12.sp, fontWeight = FontWeight.ExtraBold)
                                }
                            }
                        }
                    }

                    // Quiz CTA card
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(22.dp),
                        color = Color.White,
                        shadowElevation = 6.dp
                    ) {
                        Column(
                            modifier = Modifier.padding(16.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Text(
                                "📝 Làm bài tập tích sao",
                                fontSize = 16.sp,
                                fontWeight = FontWeight.Black,
                                color = PipoTextMain
                            )
                            Text(
                                "Hoàn thành ${profile.questionsToUnlock} câu để cộng sao ngay & đồng bộ lên TV.",
                                fontSize = 12.sp,
                                color = PipoTextMuted
                            )
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                MiniRuleChip("Đúng +5⭐", Color(0xFFDCFCE7), Color(0xFF166534))
                                MiniRuleChip("Sai −1⭐", Color(0xFFFFF1F2), Color(0xFFBE123C))
                                MiniRuleChip("Bù +2⭐", Color(0xFFFFEDD5), Color(0xFFC2410C))
                            }
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .horizontalScroll(rememberScrollState()),
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                SubjectChip("Tất cả môn", selectedSubjectId == null) { selectedSubjectId = null }
                                subjects.forEach { s ->
                                    SubjectChip("${s.icon} ${s.name}", selectedSubjectId == s.id) {
                                        selectedSubjectId = s.id
                                    }
                                }
                            }
                            Button(
                                onClick = { onStartStudyQuiz(profile, selectedSubjectId) },
                                modifier = Modifier.fillMaxWidth(),
                                colors = ButtonDefaults.buttonColors(containerColor = PipoPink),
                                shape = RoundedCornerShape(16.dp)
                            ) {
                                Text(
                                    "▶ Bắt đầu làm ${profile.questionsToUnlock} câu",
                                    fontSize = 15.sp,
                                    fontWeight = FontWeight.Black,
                                    modifier = Modifier.padding(vertical = 4.dp)
                                )
                            }
                        }
                    }

                    // Store teaser
                    Surface(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { tab = "store" },
                        shape = RoundedCornerShape(22.dp),
                        color = Color.White,
                        shadowElevation = 4.dp
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(14.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(12.dp),
                                modifier = Modifier.weight(1f)
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(42.dp)
                                        .background(Color(0xFFFEF3C7), RoundedCornerShape(13.dp)),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text("🎁", fontSize = 22.sp)
                                }
                                Column {
                                    Text(
                                        "Cửa hàng đổi quà (${eligibleRewards.size} món)",
                                        fontSize = 14.sp,
                                        fontWeight = FontWeight.Black,
                                        color = PipoTextMain
                                    )
                                    Text(
                                        "Đổi quà ngoài đời hoặc +phút xem TV",
                                        fontSize = 11.sp,
                                        color = PipoTextMuted
                                    )
                                }
                            }
                            Text("›", fontSize = 24.sp, fontWeight = FontWeight.Black, color = PipoPink)
                        }
                    }

                    // Parent mode switch (study-only vs locked device)
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(16.dp),
                        color = Color.White.copy(alpha = 0.85f)
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 14.dp, vertical = 10.dp),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                if (studyOnlyMode) "📚 Chế độ: Chỉ học (không khóa máy)" else "🔒 Chế độ: Khóa app giải trí",
                                fontSize = 12.sp,
                                fontWeight = FontWeight.Bold,
                                color = PipoTextMain
                            )
                            OutlinedButton(
                                onClick = {
                                    if (studyOnlyMode) {
                                        onToggleStudyOnlyMode(false)
                                    } else {
                                        pinText = ""
                                        pinError = ""
                                        showModePinModal = true
                                    }
                                },
                                shape = RoundedCornerShape(10.dp)
                            ) {
                                Text(
                                    if (studyOnlyMode) "Bật khóa" else "Tắt khóa",
                                    fontSize = 11.sp,
                                    fontWeight = FontWeight.ExtraBold
                                )
                            }
                        }
                    }
                } else {
                    // Store tab (2-column portrait grid)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text("🎁 Cửa hàng đổi quà", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        Surface(shape = CircleShape, color = Color(0xFFFEF3C7)) {
                            Text(
                                "⭐ ${profile.stars}",
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Black,
                                color = Color(0xFF92400E),
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                            )
                        }
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        SubjectChip("🛍️ Đổi quà (${eligibleRewards.size})", storeTab == "catalog") {
                            storeTab = "catalog"
                        }
                        val pendLabel = if (pendingCount > 0) " ($pendingCount)" else ""
                        SubjectChip("🎟️ Quà của con$pendLabel", storeTab == "my_gifts") {
                            storeTab = "my_gifts"
                        }
                    }
                    if (storeTab == "catalog") {
                        eligibleRewards.chunked(2).forEach { pair ->
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(10.dp)
                            ) {
                                pair.forEach { item ->
                                    val can = profile.stars >= item.starCost
                                    val isDigital = item.rewardType == "tv_minutes"
                                    Surface(
                                        modifier = Modifier
                                            .weight(1f)
                                            .clickable {
                                                if (can) confirmItem = item
                                                else onStartStudyQuiz(profile, selectedSubjectId)
                                            },
                                        shape = RoundedCornerShape(18.dp),
                                        color = Color.White,
                                        shadowElevation = 4.dp
                                    ) {
                                        Column(
                                            modifier = Modifier.padding(12.dp),
                                            verticalArrangement = Arrangement.spacedBy(6.dp)
                                        ) {
                                            Row(
                                                modifier = Modifier.fillMaxWidth(),
                                                horizontalArrangement = Arrangement.SpaceBetween,
                                                verticalAlignment = Alignment.Top
                                            ) {
                                                Text(item.icon, fontSize = 26.sp)
                                                Surface(
                                                    shape = CircleShape,
                                                    color = if (isDigital) Color(0xFFDCFCE7) else Color(0xFFE0F2FE)
                                                ) {
                                                    Text(
                                                        if (isDigital) "Cộng ngay" else "Bố Mẹ trao",
                                                        fontSize = 9.sp,
                                                        fontWeight = FontWeight.ExtraBold,
                                                        color = if (isDigital) Color(0xFF166534) else Color(0xFF0369A1),
                                                        modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                                                    )
                                                }
                                            }
                                            Text(
                                                item.title,
                                                fontSize = 13.sp,
                                                fontWeight = FontWeight.Black,
                                                color = PipoTextMain,
                                                maxLines = 2,
                                                overflow = TextOverflow.Ellipsis
                                            )
                                            Text(
                                                if (can) "⭐ ${item.starCost} sao" else "⭐ ${profile.stars}/${item.starCost}",
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.Black,
                                                color = Color(0xFFB45309)
                                            )
                                            Surface(
                                                modifier = Modifier.fillMaxWidth(),
                                                shape = RoundedCornerShape(10.dp),
                                                color = if (can) PipoPink else Color(0xFFFFEDD5)
                                            ) {
                                                Text(
                                                    if (can) "Đổi ngay" else "Học kiếm thêm",
                                                    fontSize = 11.sp,
                                                    fontWeight = FontWeight.ExtraBold,
                                                    color = if (can) Color.White else Color(0xFFC2410C),
                                                    textAlign = TextAlign.Center,
                                                    modifier = Modifier.padding(vertical = 6.dp)
                                                )
                                            }
                                        }
                                    }
                                }
                                if (pair.size == 1) Spacer(Modifier.weight(1f))
                            }
                        }
                    } else {
                        if (myRedemptions.isEmpty()) {
                            Text(
                                "Chưa đổi món quà nào.",
                                fontSize = 13.sp,
                                color = PipoTextMuted,
                                modifier = Modifier.padding(vertical = 20.dp)
                            )
                        } else {
                            myRedemptions.forEach { rd ->
                                val (lbl, bg, fg) = when (rd.status) {
                                    "fulfilled" -> Triple("✅ Đã nhận", Color(0xFFDCFCE7), Color(0xFF166534))
                                    "rejected" -> Triple("↩ Hoàn sao", Color(0xFFFFF1F2), Color(0xFFBE123C))
                                    else -> Triple("⏳ Chờ trao", Color(0xFFFEF3C7), Color(0xFFB45309))
                                }
                                Surface(
                                    modifier = Modifier.fillMaxWidth(),
                                    shape = RoundedCornerShape(16.dp),
                                    color = Color.White,
                                    shadowElevation = 3.dp
                                ) {
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .padding(12.dp),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Row(
                                            verticalAlignment = Alignment.CenterVertically,
                                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                                            modifier = Modifier.weight(1f)
                                        ) {
                                            Text(rd.rewardIcon, fontSize = 24.sp)
                                            Column {
                                                Text(rd.rewardTitle, fontSize = 13.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                                Text("${rd.starCost} ⭐", fontSize = 11.sp, color = PipoTextMuted)
                                            }
                                        }
                                        Surface(shape = CircleShape, color = bg) {
                                            Text(
                                                lbl,
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = fg,
                                                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
            }

            // Bottom Navigation (3 big touch tabs)
            Surface(color = Color.White, shadowElevation = 10.dp) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    PhoneNavTab("🏠", "Trang chủ", tab == "home", Modifier.weight(1f)) { tab = "home" }
                    PhoneNavTab("📝", "Học ngay", false, Modifier.weight(1f)) {
                        onStartStudyQuiz(profile, selectedSubjectId)
                    }
                    PhoneNavTab("🎁", "Đổi quà", tab == "store", Modifier.weight(1f)) { tab = "store" }
                }
            }
        }

        // Redeem confirm modal
        val item = confirmItem
        if (item != null) {
            val after = (profile.stars - item.starCost).coerceAtLeast(0)
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A)),
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 24.dp),
                    shape = RoundedCornerShape(26.dp),
                    color = Color.White
                ) {
                    Column(
                        modifier = Modifier.padding(22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text(item.icon, fontSize = 42.sp)
                        Spacer(Modifier.height(6.dp))
                        Text("Đổi “${item.title}”?", fontSize = 19.sp, fontWeight = FontWeight.Black, color = PipoTextMain, textAlign = TextAlign.Center)
                        Spacer(Modifier.height(8.dp))
                        Text("⭐ ${profile.stars} − ${item.starCost} → còn $after ⭐", fontSize = 15.sp, fontWeight = FontWeight.Black, color = PipoGreen)
                        Spacer(Modifier.height(16.dp))
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(
                                onClick = { confirmItem = null },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(14.dp)
                            ) {
                                Text("Hủy bỏ", fontWeight = FontWeight.Bold)
                            }
                            Button(
                                onClick = {
                                    val chosen = item
                                    confirmItem = null
                                    storeTab = "my_gifts"
                                    onRedeemReward(profile, chosen)
                                },
                                modifier = Modifier.weight(1.2f),
                                colors = ButtonDefaults.buttonColors(containerColor = PipoPink),
                                shape = RoundedCornerShape(14.dp)
                            ) {
                                Text("✓ Đổi ngay", fontWeight = FontWeight.Black)
                            }
                        }
                    }
                }
            }
        }

        // Parent PIN modal to disable lock mode on phone
        if (showModePinModal) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color(0x990F172A)),
                contentAlignment = Alignment.Center
            ) {
                Surface(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 24.dp),
                    shape = RoundedCornerShape(24.dp),
                    color = Color.White
                ) {
                    Column(
                        modifier = Modifier.padding(20.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Text("🔐 PIN Bố Mẹ", fontSize = 18.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        Text("Nhập mã PIN phụ huynh để chuyển sang chế độ Chỉ học (không khóa app).", fontSize = 12.sp, color = PipoTextMuted)
                        OutlinedTextField(
                            value = pinText,
                            onValueChange = { if (it.length <= 6) pinText = it.filter(Char::isDigit) },
                            label = { Text("Mã PIN") },
                            visualTransformation = PasswordVisualTransformation(),
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth()
                        )
                        if (pinError.isNotBlank()) {
                            Text(pinError, color = PipoPink, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                        }
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(
                                onClick = { showModePinModal = false },
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(12.dp)
                            ) {
                                Text("Hủy")
                            }
                            Button(
                                onClick = {
                                    onVerifyParentPin(pinText) { ok, err ->
                                        if (ok) {
                                            showModePinModal = false
                                            onToggleStudyOnlyMode(true)
                                        } else {
                                            pinError = err ?: "Mã PIN không đúng."
                                        }
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                colors = ButtonDefaults.buttonColors(containerColor = PipoPink),
                                shape = RoundedCornerShape(12.dp)
                            ) {
                                Text("Xác nhận", fontWeight = FontWeight.Black)
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MiniRuleChip(label: String, bg: Color, fg: Color) {
    Surface(shape = CircleShape, color = bg) {
        Text(
            label,
            fontSize = 11.sp,
            fontWeight = FontWeight.ExtraBold,
            color = fg,
            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
        )
    }
}

@Composable
private fun SubjectChip(label: String, active: Boolean, onClick: () -> Unit) {
    Surface(
        shape = RoundedCornerShape(12.dp),
        color = if (active) Color(0xFFE0F2FE) else Color(0xFFF8FAFC),
        border = androidx.compose.foundation.BorderStroke(
            1.dp,
            if (active) PipoBlue else PipoBorder
        ),
        modifier = Modifier.clickable(onClick = onClick)
    ) {
        Text(
            label,
            fontSize = 12.sp,
            fontWeight = FontWeight.ExtraBold,
            color = if (active) Color(0xFF0369A1) else PipoTextMain,
            modifier = Modifier.padding(horizontal = 11.dp, vertical = 6.dp)
        )
    }
}

@Composable
private fun PhoneNavTab(
    icon: String,
    label: String,
    active: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit
) {
    Surface(
        modifier = modifier.clickable(onClick = onClick),
        shape = RoundedCornerShape(14.dp),
        color = if (active) Color(0x1AE41E66) else Color.Transparent
    ) {
        Column(
            modifier = Modifier.padding(vertical = 7.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text(icon, fontSize = 18.sp)
            Spacer(Modifier.height(2.dp))
            Text(
                label,
                fontSize = 11.sp,
                fontWeight = FontWeight.ExtraBold,
                color = if (active) PipoPink else PipoTextMuted
            )
        }
    }
}
