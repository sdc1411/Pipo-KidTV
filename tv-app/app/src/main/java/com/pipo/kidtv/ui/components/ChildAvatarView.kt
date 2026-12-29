package com.pipo.kidtv.ui.components

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.pipo.kidtv.data.QuestionImageLoader

@Composable
fun ChildAvatarView(
    emoji: String,
    avatarUrl: String,
    serverBaseUrl: String,
    tvToken: String,
    bgColor: Color,
    size: Dp = 72.dp,
    emojiFontSize: TextUnit = 38.sp,
    contentDescription: String = "Avatar"
) {
    val bmp by produceState<Bitmap?>(
        initialValue = null,
        key1 = avatarUrl,
        key2 = serverBaseUrl,
        key3 = tvToken
    ) {
        value = if (avatarUrl.isNotBlank()) {
            QuestionImageLoader.load(serverBaseUrl, avatarUrl, tvToken)
        } else {
            null
        }
    }

    Box(
        modifier = Modifier
            .size(size)
            .clip(CircleShape)
            .background(bgColor, CircleShape),
        contentAlignment = Alignment.Center
    ) {
        val loaded = bmp
        if (loaded != null) {
            Image(
                bitmap = loaded.asImageBitmap(),
                contentDescription = contentDescription,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize()
            )
        } else {
            Text(emoji.ifBlank { "🧒" }, fontSize = emojiFontSize)
        }
    }
}
