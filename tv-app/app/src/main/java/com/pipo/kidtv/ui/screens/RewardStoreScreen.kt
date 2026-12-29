package com.pipo.kidtv.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.RewardItem
import com.pipo.kidtv.data.RewardRedemption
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

@Composable
fun RewardStoreScreen(
    profile: TvProfile,
    rewards: List<RewardItem>,
    redemptions: List<RewardRedemption>,
    serverBaseUrl: String,
    tvToken: String,
    noticeMessage: String? = null,
    onRedeem: (RewardItem) -> Unit,
    onStartEarnQuiz: () -> Unit,
    onBack: () -> Unit
) {
    var selectedTab by remember { mutableStateOf("catalog") }
    var confirmItem by remember { mutableStateOf<RewardItem?>(null) }
    val firstGiftFocus = remember { FocusRequester() }
    val confirmBtnFocus = remember { FocusRequester() }

    val eligibleRewards = remember(rewards, profile.id) {
        rewards.filter { it.enabled && (it.childId.isBlank() || it.childId == profile.id) }
    }
    val myRedemptions = remember(redemptions, profile.id) {
        redemptions.filter { it.childId == profile.id }
    }
    val pendingCount = remember(myRedemptions) { myRedemptions.count { it.status == "pending" } }

    LaunchedEffect(selectedTab, eligibleRewards.size, confirmItem) {
        withFrameNanos {}
        delay(80L)
        if (confirmItem != null) {
            runCatching { confirmBtnFocus.requestFocus() }
        } else if (selectedTab == "catalog" && eligibleRewards.isNotEmpty()) {
            runCatching { firstGiftFocus.requestFocus() }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.linearGradient(listOf(PipoPastelCream, PipoPastelSky, PipoPastelPink)))
            .padding(horizontal = 32.dp, vertical = 18.dp)
    ) {
        Column(modifier = Modifier.fillMaxSize()) {
            // Header
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp)
                ) {
                    DpadFocusableCard(onClick = onBack, cornerRadius = 999.dp, normalBorderColor = PipoBorder) {
                        Text(
                            "← Quay lại",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = PipoTextMain,
                            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                        )
                    }
                    Surface(shape = CircleShape, color = Color.White, shadowElevation = 4.dp) {
                        Row(
                            modifier = Modifier.padding(start = 6.dp, end = 14.dp, top = 5.dp, bottom = 5.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            ChildAvatarView(
                                emoji = profile.avatar,
                                avatarUrl = profile.avatarUrl,
                                serverBaseUrl = serverBaseUrl,
                                tvToken = tvToken,
                                bgColor = parseColorSafe(profile.bgSoftHex, Color(0xFFFCE7F3)),
                                size = 34.dp,
                                emojiFontSize = 18.sp,
                                contentDescription = profile.name
                            )
                            Text(profile.name, fontSize = 15.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                        }
                    }
                    Surface(shape = CircleShape, color = Color(0xFFFEF3C7)) {
                        Text(
                            "⭐ ${profile.stars} sao",
                            fontSize = 16.sp,
                            fontWeight = FontWeight.Black,
                            color = Color(0xFF92400E),
                            modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp)
                        )
                    }
                }
                DpadFocusableCard(
                    onClick = onStartEarnQuiz,
                    containerColor = PipoOrange,
                    normalBorderColor = PipoOrange,
                    cornerRadius = 999.dp
                ) {
                    Text(
                        "📝 Làm bài tích sao (+5⭐/câu)",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Black,
                        color = Color.White,
                        modifier = Modifier.padding(horizontal = 18.dp, vertical = 9.dp)
                    )
                }
            }

            Spacer(Modifier.height(12.dp))

            // Sub-tabs
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    DpadFocusableCard(
                        onClick = { selectedTab = "catalog" },
                        containerColor = if (selectedTab == "catalog") Color(0xFF0F172A) else Color.White,
                        normalBorderColor = if (selectedTab == "catalog") Color(0xFF0F172A) else PipoBorder,
                        cornerRadius = 999.dp
                    ) {
                        Text(
                            "🎁 Đổi quà (${eligibleRewards.size})",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = if (selectedTab == "catalog") Color.White else PipoTextMain,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 8.dp)
                        )
                    }
                    DpadFocusableCard(
                        onClick = { selectedTab = "my_gifts" },
                        containerColor = if (selectedTab == "my_gifts") Color(0xFF0F172A) else Color.White,
                        normalBorderColor = if (selectedTab == "my_gifts") Color(0xFF0F172A) else PipoBorder,
                        cornerRadius = 999.dp
                    ) {
                        val badge = if (pendingCount > 0) " ($pendingCount chờ)" else ""
                        Text(
                            "🎟️ Quà của con$badge",
                            fontSize = 14.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = if (selectedTab == "my_gifts") Color.White else PipoTextMain,
                            modifier = Modifier.padding(horizontal = 18.dp, vertical = 8.dp)
                        )
                    }
                }
                if (!noticeMessage.isNullOrBlank()) {
                    Surface(shape = CircleShape, color = Color(0xFFDCFCE7)) {
                        Text(
                            noticeMessage,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = Color(0xFF166534),
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)
                        )
                    }
                }
            }

            Spacer(Modifier.height(12.dp))

            if (selectedTab == "catalog") {
                if (eligibleRewards.isEmpty()) {
                    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text(
                            "Chưa có món quà nào. Bố Mẹ hãy thêm quà trong tab Live → Quà tặng & Sao nhé!",
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Bold,
                            color = PipoTextMuted,
                            textAlign = TextAlign.Center
                        )
                    }
                } else {
                    LazyVerticalGrid(
                        columns = GridCells.Fixed(3),
                        modifier = Modifier.fillMaxSize(),
                        contentPadding = PaddingValues(top = 12.dp, bottom = 20.dp, start = 8.dp, end = 8.dp),
                        horizontalArrangement = Arrangement.spacedBy(14.dp),
                        verticalArrangement = Arrangement.spacedBy(14.dp)
                    ) {
                        itemsIndexed(eligibleRewards, key = { _, item -> item.id }) { idx, item ->
                            val canAfford = profile.stars >= item.starCost
                            val pct = (profile.stars.toFloat() / item.starCost.coerceAtLeast(1)).coerceIn(0f, 1f)
                            val remain = (item.starCost - profile.stars).coerceAtLeast(0)
                            val isDigital = item.rewardType == "tv_minutes"
                            DpadFocusableCard(
                                onClick = {
                                    if (canAfford) confirmItem = item else onStartEarnQuiz()
                                },
                                modifier = if (idx == 0) Modifier.focusRequester(firstGiftFocus) else Modifier,
                                cornerRadius = 22.dp
                            ) {
                                Column(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(16.dp),
                                    verticalArrangement = Arrangement.spacedBy(8.dp)
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Text(item.icon, fontSize = 32.sp)
                                        Surface(
                                            shape = CircleShape,
                                            color = if (isDigital) Color(0xFFDCFCE7) else Color(0xFFE0F2FE)
                                        ) {
                                            Text(
                                                if (isDigital) "Cộng ngay" else "Bố Mẹ trao",
                                                fontSize = 11.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = if (isDigital) Color(0xFF166534) else Color(0xFF0369A1),
                                                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                                            )
                                        }
                                    }
                                    Text(
                                        item.title,
                                        fontSize = 17.sp,
                                        fontWeight = FontWeight.Black,
                                        color = PipoTextMain,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                    Text(
                                        item.description.ifBlank {
                                            if (isDigital) "+${item.minutesValue} phút xem TV" else "Quà ngoài đời thực"
                                        },
                                        fontSize = 12.sp,
                                        color = PipoTextMuted,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis
                                    )
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Text(
                                            if (canAfford) "⭐ ${item.starCost} sao" else "⭐ ${profile.stars}/${item.starCost}",
                                            fontSize = 15.sp,
                                            fontWeight = FontWeight.Black,
                                            color = if (canAfford) Color(0xFFB45309) else PipoTextMuted
                                        )
                                        Surface(
                                            shape = RoundedCornerShape(10.dp),
                                            color = if (canAfford) PipoPink else Color(0xFFFFEDD5)
                                        ) {
                                            Text(
                                                if (canAfford) "Đổi ngay" else "Kiếm thêm",
                                                fontSize = 12.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = if (canAfford) Color.White else Color(0xFFC2410C),
                                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)
                                            )
                                        }
                                    }
                                    if (!canAfford) {
                                        Box(
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .height(6.dp)
                                                .background(Color(0xFFF1F5F9), CircleShape)
                                        ) {
                                            Box(
                                                modifier = Modifier
                                                    .fillMaxWidth(pct)
                                                    .height(6.dp)
                                                    .background(PipoOrange, CircleShape)
                                            )
                                        }
                                        Text(
                                            "Còn thiếu $remain ⭐",
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = PipoTextMuted
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            } else {
                if (myRedemptions.isEmpty()) {
                    Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                        Text(
                            "${profile.name} chưa đổi món quà nào. Chọn quà bên tab “Đổi quà” nhé!",
                            fontSize = 17.sp,
                            fontWeight = FontWeight.Bold,
                            color = PipoTextMuted
                        )
                    }
                } else {
                    LazyColumn(
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                        contentPadding = PaddingValues(top = 8.dp, bottom = 20.dp, start = 6.dp, end = 6.dp)
                    ) {
                        items(myRedemptions, key = { it.id }) { rd ->
                            val (label, bg, fg) = when (rd.status) {
                                "fulfilled" -> Triple("✅ Đã nhận", Color(0xFFDCFCE7), Color(0xFF166534))
                                "rejected" -> Triple("↩ Đã hoàn sao", Color(0xFFFFF1F2), Color(0xFFBE123C))
                                else -> Triple("⏳ Chờ Bố Mẹ trao", Color(0xFFFEF3C7), Color(0xFFB45309))
                            }
                            Surface(
                                modifier = Modifier.fillMaxWidth(),
                                shape = RoundedCornerShape(18.dp),
                                color = Color.White,
                                shadowElevation = 4.dp
                            ) {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(horizontal = 18.dp, vertical = 14.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                                    ) {
                                        Text(rd.rewardIcon, fontSize = 28.sp)
                                        Column {
                                            Text(rd.rewardTitle, fontSize = 16.sp, fontWeight = FontWeight.Black, color = PipoTextMain)
                                            Text(
                                                "Đã đổi ${rd.starCost} ⭐ • ${rd.createdAt.replace('T', ' ').take(16)}",
                                                fontSize = 12.sp,
                                                color = PipoTextMuted
                                            )
                                        }
                                    }
                                    Surface(shape = CircleShape, color = bg) {
                                        Text(
                                            label,
                                            fontSize = 13.sp,
                                            fontWeight = FontWeight.ExtraBold,
                                            color = fg,
                                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Confirmation Modal (explicit Cancel/Confirm only)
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
                    modifier = Modifier.width(480.dp),
                    shape = RoundedCornerShape(28.dp),
                    color = Color.White,
                    shadowElevation = 20.dp
                ) {
                    Column(
                        modifier = Modifier.padding(28.dp),
                        horizontalAlignment = Alignment.CenterHorizontally
                    ) {
                        Text(item.icon, fontSize = 48.sp)
                        Spacer(Modifier.height(8.dp))
                        Text(
                            "Đổi “${item.title}”?",
                            fontSize = 22.sp,
                            fontWeight = FontWeight.Black,
                            color = PipoTextMain,
                            textAlign = TextAlign.Center
                        )
                        Spacer(Modifier.height(10.dp))
                        Surface(shape = RoundedCornerShape(14.dp), color = Color(0xFFF8FAFC)) {
                            Text(
                                "⭐ ${profile.stars}  −  ${item.starCost}  →  còn $after ⭐",
                                fontSize = 18.sp,
                                fontWeight = FontWeight.Black,
                                color = PipoGreen,
                                modifier = Modifier.padding(horizontal = 20.dp, vertical = 10.dp)
                            )
                        }
                        Spacer(Modifier.height(8.dp))
                        Text(
                            if (item.rewardType == "tv_minutes") {
                                "Quà tự động cộng +${item.minutesValue} phút vào giờ xem TV hôm nay."
                            } else {
                                "Sẽ gửi thông báo để Bố Mẹ xác nhận & trao quà cho con."
                            },
                            fontSize = 13.sp,
                            color = PipoTextMuted,
                            textAlign = TextAlign.Center
                        )
                        Spacer(Modifier.height(20.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            DpadFocusableCard(
                                onClick = { confirmItem = null },
                                containerColor = Color(0xFFF1F5F9),
                                normalBorderColor = PipoBorder,
                                cornerRadius = 999.dp
                            ) {
                                Text(
                                    "Hủy bỏ",
                                    fontSize = 15.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = PipoTextMain,
                                    modifier = Modifier.padding(horizontal = 22.dp, vertical = 11.dp)
                                )
                            }
                            DpadFocusableCard(
                                onClick = {
                                    val chosen = item
                                    confirmItem = null
                                    selectedTab = "my_gifts"
                                    onRedeem(chosen)
                                },
                                modifier = Modifier.focusRequester(confirmBtnFocus),
                                containerColor = PipoPink,
                                normalBorderColor = PipoPink,
                                cornerRadius = 999.dp
                            ) {
                                Text(
                                    "✓ Xác nhận đổi",
                                    fontSize = 15.sp,
                                    fontWeight = FontWeight.Black,
                                    color = Color.White,
                                    modifier = Modifier.padding(horizontal = 24.dp, vertical = 11.dp)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}
