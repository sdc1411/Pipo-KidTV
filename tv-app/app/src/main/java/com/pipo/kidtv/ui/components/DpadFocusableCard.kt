package com.pipo.kidtv.ui.components

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.LocalIndication
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.pipo.kidtv.guard.KidTvGuardService
import com.pipo.kidtv.ui.theme.PipoPink

private val FocusYellow = Color(0xFFFACC15)
private val FocusPinkBg = Color(0xFFFFF0F5)

@Composable
fun DpadFocusableCard(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    containerColor: Color = Color.White,
    normalBorderColor: Color = Color.White,
    focusBorderColor: Color? = null,
    cornerRadius: Dp = 26.dp,
    enabled: Boolean = true,
    playDefaultClickSound: Boolean = true,
    onFocusStateChanged: ((Boolean) -> Unit)? = null,
    content: @Composable () -> Unit
) {
    val interactionSource = remember { MutableInteractionSource() }
    val interactionFocused by interactionSource.collectIsFocusedAsState()
    var nodeFocused by remember { mutableStateOf(false) }
    var hasMounted by remember { mutableStateOf(false) }
    val focused = interactionFocused || nodeFocused
    val scale by animateFloatAsState(if (focused) 1.06f else 1f, label = "dpad_scale")

    val resolvedFocusBorder = focusBorderColor ?: if (containerColor == PipoPink) FocusYellow else PipoPink
    val resolvedContainer = if (focused && containerColor == Color.White) FocusPinkBg else containerColor

    // Disable Material3 grey state-layer overlay so focused pastel cards stay bright and vivid
    CompositionLocalProvider(LocalIndication provides NoIndication) {
        Surface(
            onClick = {
                if (playDefaultClickSound) {
                    KidTvGuardService.playClick()
                }
                onClick()
            },
            enabled = enabled,
            interactionSource = interactionSource,
            modifier = modifier
                .onFocusChanged {
                    val next = it.isFocused || it.hasFocus
                    if (nodeFocused != next) {
                        nodeFocused = next
                        if (next && hasMounted) {
                            KidTvGuardService.playFocus()
                        }
                        hasMounted = true
                        onFocusStateChanged?.invoke(next)
                    } else if (!hasMounted) {
                        hasMounted = true
                    }
                }
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                },
            shape = RoundedCornerShape(cornerRadius),
            color = resolvedContainer,
            border = BorderStroke(
                width = if (focused) 4.dp else 2.dp,
                color = if (focused) resolvedFocusBorder else normalBorderColor
            ),
            shadowElevation = if (focused) 20.dp else 6.dp
        ) {
            content()
        }
    }
}

private object NoIndication : androidx.compose.foundation.IndicationNodeFactory {
    override fun create(interactionSource: InteractionSourceCompat): androidx.compose.ui.node.DelegatableNode =
        object : androidx.compose.ui.Modifier.Node() {}

    override fun hashCode(): Int = 0
    override fun equals(other: Any?): Boolean = other === this
}

private typealias InteractionSourceCompat = androidx.compose.foundation.interaction.InteractionSource
