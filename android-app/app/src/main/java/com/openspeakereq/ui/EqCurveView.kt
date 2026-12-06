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
import kotlin.math.cos
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.pow
import kotlin.math.sin

/**
 * EqCurveView.kt
 * Vista personalizada OLED oscura para renderizar en tiempo real la curva de
 * respuesta en frecuencia (20 Hz a 20 kHz), corte HPF y línea de Pre-Ganancia.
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

        val yPre = dbToY(active.preGainDb)
        canvas.drawLine(padLeft, yPre, w - padRight, yPre, preGainPaint)

        val points = 140
        val zeroY = dbToY(0.0)
        curvePath.reset()
        fillPath.reset()

        for (i in 0 until points) {
            val t = i.toDouble() / (points - 1)
            val freq = minHz * (maxHz / minHz).pow(t)
            var db = 0.0

            if (hpfEnabled && active.hpfHz > 10) {
                val ratio = active.hpfHz.toDouble() / freq
                val magSq = 1.0 / (1.0 + ratio.pow(8.0))
                db += 10.0 * log10(max(1e-8, magSq))
            }

            for (b in active.bandsHz.indices) {
                val g = active.combinedGains[b]
                if (kotlin.math.abs(g) > 0.01) {
                    db += evalPeakingDb(freq, active.bandsHz[b].toDouble(), active.qFactor.toDouble(), g, 48000.0)
                }
            }

            val x = freqToX(freq)
            val y = dbToY(db)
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

    private fun evalPeakingDb(freq: Double, fc: Double, q: Double, gainDb: Double, fs: Double): Double {
        val a = 10.0.pow(gainDb / 40.0)
        val w0 = (2.0 * Math.PI * fc) / fs
        val alpha = sin(w0) / (2.0 * q)
        val b0 = 1.0 + alpha * a
        val b1 = -2.0 * cos(w0)
        val b2 = 1.0 - alpha * a
        val a0 = 1.0 + alpha / a
        val a1 = -2.0 * cos(w0)
        val a2 = 1.0 - alpha / a

        val w = (2.0 * Math.PI * freq) / fs
        val cos1 = cos(w)
        val cos2 = cos(2.0 * w)
        val sin1 = sin(w)
        val sin2 = sin(2.0 * w)

        val nb0 = b0 / a0; val nb1 = b1 / a0; val nb2 = b2 / a0
        val na1 = a1 / a0; val na2 = a2 / a0

        val numRe = nb0 + nb1 * cos1 + nb2 * cos2
        val numIm = -nb1 * sin1 - nb2 * sin2
        val denRe = 1.0 + na1 * cos1 + na2 * cos2
        val denIm = -na1 * sin1 - na2 * sin2

        val magSq = (numRe * numRe + numIm * numIm) / max(1e-12, denRe * denRe + denIm * denIm)
        return 10.0 * log10(max(1e-8, magSq))
    }
}
