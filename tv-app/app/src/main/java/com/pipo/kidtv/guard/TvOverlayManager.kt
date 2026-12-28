package com.pipo.kidtv.guard

import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import com.pipo.kidtv.R
import com.pipo.kidtv.data.IncomingTvMessage

class TvOverlayManager(private val context: Context) {
    private val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private val boldFont: Typeface? = runCatching {
        ResourcesCompat.getFont(context, R.font.svn_gilroy_bold)
    }.getOrNull()

    private var timerView: TextView? = null
    private var bannerView: TextView? = null
    private var popupView: View? = null
    private var bannerHideRunnable: Runnable? = null

    private fun canDraw(): Boolean = Settings.canDrawOverlays(context)

    fun updateMiniTimer(visible: Boolean, text: String, warning: Boolean) {
        mainHandler.post {
            if (!canDraw() || !visible) {
                removeViewSafe(timerView)
                timerView = null
                return@post
            }
            val tv = timerView ?: TextView(context).also { view ->
                view.setPadding(dp(16), dp(8), dp(16), dp(8))
                view.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
                view.typeface = boldFont ?: Typeface.DEFAULT_BOLD
                val params = WindowManager.LayoutParams(
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                    PixelFormat.TRANSLUCENT
                ).apply {
                    gravity = Gravity.TOP or Gravity.END
                    x = dp(24)
                    y = dp(20)
                }
                runCatching { wm.addView(view, params) }
                timerView = view
            }
            val bg = GradientDrawable().apply {
                cornerRadius = dp(24).toFloat()
                setColor(Color.parseColor("#F5FFFFFF"))
                setStroke(dp(2), Color.parseColor(if (warning) "#F97316" else "#48B158"))
            }
            tv.background = bg
            tv.setTextColor(Color.parseColor(if (warning) "#C2410C" else "#334155"))
            tv.text = text
        }
    }

    fun showBanner(text: String, bgHex: String = "#E41E66", durationSec: Int = 15) {
        mainHandler.post {
            if (!canDraw()) return@post
            bannerHideRunnable?.let { mainHandler.removeCallbacks(it) }
            removeViewSafe(bannerView)

            val tv = TextView(context).apply {
                this.text = text
                setTextColor(Color.WHITE)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 18f)
                typeface = boldFont ?: Typeface.DEFAULT_BOLD
                setPadding(dp(26), dp(14), dp(26), dp(14))
                background = GradientDrawable().apply {
                    cornerRadius = dp(32).toFloat()
                    setColor(Color.parseColor(bgHex))
                    setStroke(dp(2), Color.parseColor("#66FFFFFF"))
                }
                gravity = Gravity.CENTER
            }
            val params = WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,
                PixelFormat.TRANSLUCENT
            ).apply {
                gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
                y = dp(24)
            }
            runCatching { wm.addView(tv, params) }
            bannerView = tv
            val hide = Runnable {
                removeViewSafe(bannerView)
                bannerView = null
            }
            bannerHideRunnable = hide
            mainHandler.postDelayed(hide, durationSec.coerceIn(5, 60) * 1000L)
        }
    }

    fun showUrgentPopup(msg: IncomingTvMessage, onAck: () -> Unit) {
        mainHandler.post {
            if (!canDraw()) return@post
            removeViewSafe(popupView)

            val root = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                setBackgroundColor(Color.parseColor("#B30F172A"))
                setPadding(dp(32), dp(32), dp(32), dp(32))
            }

            val card = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                setPadding(dp(36), dp(28), dp(36), dp(28))
                background = GradientDrawable().apply {
                    cornerRadius = dp(28).toFloat()
                    setColor(Color.WHITE)
                    setStroke(dp(3), Color.parseColor("#E41E66"))
                }
            }

            val tag = TextView(context).apply {
                text = "📢 Tin nhắn từ ${msg.sender}"
                setTextColor(Color.parseColor("#E41E66"))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
                typeface = boldFont ?: Typeface.DEFAULT_BOLD
            }
            val body = TextView(context).apply {
                text = msg.text
                setTextColor(Color.parseColor("#334155"))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 26f)
                typeface = boldFont ?: Typeface.DEFAULT_BOLD
                gravity = Gravity.CENTER
                setPadding(0, dp(16), 0, dp(24))
            }
            val btn = Button(context).apply {
                text = "✅ Con đã hiểu (OK)"
                setTextColor(Color.WHITE)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 18f)
                typeface = boldFont ?: Typeface.DEFAULT_BOLD
                isAllCaps = false
                setPadding(dp(32), dp(14), dp(32), dp(14))
                background = GradientDrawable().apply {
                    cornerRadius = dp(18).toFloat()
                    setColor(Color.parseColor("#48B158"))
                }
                isFocusable = true
                setOnClickListener {
                    removeViewSafe(popupView)
                    popupView = null
                    onAck()
                }
            }

            card.addView(tag)
            card.addView(body)
            card.addView(btn)
            root.addView(
                card,
                LinearLayout.LayoutParams(dp(580), LinearLayout.LayoutParams.WRAP_CONTENT)
            )

            val params = WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
            )
            runCatching { wm.addView(root, params) }
            popupView = root
            btn.requestFocus()
        }
    }

    fun clearAll() {
        mainHandler.post {
            bannerHideRunnable?.let { mainHandler.removeCallbacks(it) }
            removeViewSafe(timerView)
            removeViewSafe(bannerView)
            removeViewSafe(popupView)
            timerView = null
            bannerView = null
            popupView = null
        }
    }

    private fun removeViewSafe(view: View?) {
        if (view != null) {
            runCatching { wm.removeView(view) }
        }
    }

    private fun dp(value: Int): Int =
        TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            context.resources.displayMetrics
        ).toInt()
}
