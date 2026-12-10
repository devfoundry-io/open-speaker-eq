package com.openspeakereq.ui

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.DashPathEffect
import android.graphics.Paint
import android.graphics.Path
import android.util.AttributeSet
import android.view.View
import com.openspeakereq.dsp.EqCalculator
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow

/**
 * EqCurveView.kt
 * Vista personalizada OLED oscura v2.0 para renderizar en tiempo real la curva analítica de
 * respuesta en frecuencia (HPF + 10 bandas + Posición Acústica + Filtros Notch) y Pre-Ganancia.
 */
class EqCurveView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null,
    defStyleAttr: Int = 0
) : View(context, attrs, defStyleAttr) {

    private var profile: EqCalculator.DspProfile? = null
    private var hpfEnabled: Boolean = true
    private var bypassed: Boolean = false

    private fun dp(value: Float): Float = value * resources.displayMetrics.density
    private fun sp(value: Float): Float = value * resources.displayMetrics.scaledDensity

    private val bgPaint = Paint().apply {
        color = Color.parseColor("#070C18")
        style = Paint.Style.FILL
    }

    private val gridPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#162032")
        strokeWidth = dp(1f)
        style = Paint.Style.STROKE
    }

    private val zeroPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#334155")
        strokeWidth = dp(1.25f)
        style = Paint.Style.STROKE
    }

    private val labelPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#94A3B8")
        textSize = sp(10.5f)
    }

    private val hpfPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#F43F5E")
        strokeWidth = dp(1.5f)
        style = Paint.Style.STROKE
        pathEffect = DashPathEffect(floatArrayOf(dp(5f), dp(4f)), 0f)
    }

    private val preGainPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#22C55E")
        strokeWidth = dp(1.25f)
        style = Paint.Style.STROKE
        pathEffect = DashPathEffect(floatArrayOf(dp(4f), dp(4f)), 0f)
    }

    private val notchMarkerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#F59E0B")
        strokeWidth = dp(1.2f)
        style = Paint.Style.STROKE
        pathEffect = DashPathEffect(floatArrayOf(dp(3f), dp(3f)), 0f)
    }

    private val sibilanceMarkerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#C084FC")
        strokeWidth = dp(1.3f)
        style = Paint.Style.STROKE
        pathEffect = DashPathEffect(floatArrayOf(dp(4f), dp(3f)), 0f)
    }

    private val curvePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#38BDF8")
        strokeWidth = dp(2.4f)
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }

    private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#2838BDF8")
        style = Paint.Style.FILL
    }

    private val dotPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.parseColor("#7DD3FC")
        style = Paint.Style.FILL
    }

    private val curvePath = Path()
    private val fillPath = Path()

    fun updateCurve(newProfile: EqCalculator.DspProfile, isHpfEnabled: Boolean, isBypassed: Boolean) {
        profile = newProfile
        hpfEnabled = isHpfEnabled
        bypassed = isBypassed
        curvePaint.color = Color.parseColor(if (isBypassed) "#64748B" else "#38BDF8")
        fillPaint.color = Color.parseColor(if (isBypassed) "#1894A3B8" else "#2838BDF8")
        dotPaint.color = Color.parseColor(if (isBypassed) "#94A3B8" else "#7DD3FC")
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val w = width.toFloat()
        val h = height.toFloat()
        if (w <= 0f || h <= 0f) return

        canvas.drawRect(0f, 0f, w, h, bgPaint)

        val padLeft = dp(34f)
        val padRight = dp(12f)
        val padTop = dp(12f)
        val padBottom = dp(22f)
        val plotW = max(10f, w - padLeft - padRight)
        val plotH = max(10f, h - padTop - padBottom)

        val minHz = 20.0
        val maxHz = 20000.0
        val minDb = -15.0
        val maxDb = 15.0

        fun freqToX(freq: Double): Float {
            val norm = log10(freq / minHz) / log10(maxHz / minHz)
            return (padLeft + norm * plotW).toFloat()
        }

        fun dbToY(db: Double): Float {
            val clamped = db.coerceIn(minDb, maxDb)
            val norm = (maxDb - clamped) / (maxDb - minDb)
            return (padTop + norm * plotH).toFloat()
        }

        labelPaint.textAlign = Paint.Align.RIGHT
        val dbMarks = intArrayOf(-12, -6, 0, 6, 12)
        for (db in dbMarks) {
            val y = dbToY(db.toDouble())
            canvas.drawLine(padLeft, y, w - padRight, y, if (db == 0) zeroPaint else gridPaint)
            val txt = if (db > 0) "+$db" else "$db"
            canvas.drawText(txt, padLeft - dp(5f), y + dp(3.5f), labelPaint)
        }

        labelPaint.textAlign = Paint.Align.CENTER
        val freqMarks = intArrayOf(31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
        for (f in freqMarks) {
            val x = freqToX(f.toDouble())
            canvas.drawLine(x, padTop, x, padTop + plotH, gridPaint)
            val lbl = if (f >= 1000) "${f / 1000}k" else "$f"
            canvas.drawText(lbl, x, h - dp(5f), labelPaint)
        }

        val active = profile ?: return

        if (hpfEnabled) {
            val xHpf = freqToX(active.hpfHz.toDouble())
            canvas.drawLine(xHpf, padTop, xHpf, padTop + plotH, hpfPaint)
        }

        for (nf in active.notchFilters) {
            val xNotch = freqToX(nf.fc.coerceIn(minHz, maxHz))
            canvas.drawLine(xNotch, padTop, xNotch, padTop + plotH, notchMarkerPaint)
        }

        if (active.sibilanceGuard.enabled && kotlin.math.abs(active.sibilanceGuard.gainDb) >= 0.05) {
            val xSib = freqToX(active.sibilanceGuard.freqHz.coerceIn(minHz, maxHz))
            canvas.drawLine(xSib, padTop, xSib, padTop + plotH, sibilanceMarkerPaint)
        }

        val yPre = dbToY(active.preGainDb)
        canvas.drawLine(padLeft, yPre, w - padRight, yPre, preGainPaint)

        val points = 160
        val freqs = DoubleArray(points) { i ->
            val t = i.toDouble() / (points - 1)
            minHz * (maxHz / minHz).pow(t)
        }
        val responseDb = EqCalculator.evaluateCombinedResponseDb(freqs, active, hpfEnabled)

        val zeroY = dbToY(0.0)
        curvePath.reset()
        fillPath.reset()

        for (i in 0 until points) {
            val x = freqToX(freqs[i])
            val y = dbToY(responseDb[i])
            if (i == 0) {
                curvePath.moveTo(x, y)
                fillPath.moveTo(x, zeroY)
                fillPath.lineTo(x, y)
            } else {
                curvePath.lineTo(x, y)
                fillPath.lineTo(x, y)
            }
        }

        fillPath.lineTo(freqToX(maxHz), zeroY)
        fillPath.close()
        canvas.drawPath(fillPath, fillPaint)
        canvas.drawPath(curvePath, curvePaint)

        for (b in active.bandsHz.indices) {
            val x = freqToX(active.bandsHz[b].toDouble())
            val y = dbToY(active.combinedGains[b])
            canvas.drawCircle(x, y, dp(3.2f), dotPaint)
        }
    }
}
