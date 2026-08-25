package app.prism8

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.AspectRatio
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.content.ContextCompat
import prism8.Payload
import prism8.Photo
import prism8.RgbImage
import java.util.concurrent.Executors

/**
 * Scan screen with the AR debug overlay (SPEC section 8: debug visibility is a
 * feature). The overlay draws the detected symbol quad with color-coded corner
 * roles and everything the decoder learned about the frame, live.
 */
class ScanActivity : ComponentActivity() {

    /** One frame's worth of overlay knowledge, in DOWNSCALED analyzer coords. */
    data class OverlayData(
        val corners: Array<DoubleArray>?,  // TL, TR, BL, BR
        val imgW: Int, val imgH: Int,      // dims the corners live in
        val rotation: Int,                 // clockwise degrees to upright
        val decoded: Boolean,
        val caption: String,
        // CameraX crop rect scaled into the same coords as the corners: with a
        // shared ViewPort the preview shows exactly this region.
        val cropL: Double, val cropT: Double, val cropW: Double, val cropH: Double,
    )

    /** Maps analyzer-frame corners through rotation + FILL_CENTER onto itself. */
    class ArOverlayView(context: Context) : View(context) {
        var data: OverlayData? = null
        private val line = Paint().apply {
            style = Paint.Style.STROKE
            strokeWidth = 6f
            isAntiAlias = true
        }
        private val dot = Paint().apply { style = Paint.Style.FILL; isAntiAlias = true }
        private val text = Paint().apply {
            color = Color.WHITE
            textSize = 34f
            isAntiAlias = true
            setShadowLayer(4f, 0f, 0f, Color.BLACK)
        }
        private val roleColors = intArrayOf(
            Color.rgb(255, 80, 80),   // TL
            Color.rgb(80, 220, 80),   // TR
            Color.rgb(100, 140, 255), // BL
            Color.rgb(255, 210, 60),  // BR
        )

        override fun onDraw(canvas: Canvas) {
            val d = data ?: return
            val corners = d.corners ?: return

            // 1. shift into crop-rect coords, then rotate upright
            val cw = d.cropW
            val chh = d.cropH
            val rw = if (d.rotation == 90 || d.rotation == 270) chh else cw
            val rh = if (d.rotation == 90 || d.rotation == 270) cw else chh
            fun rot(pIn: DoubleArray): DoubleArray {
                val p = doubleArrayOf(pIn[0] - d.cropL, pIn[1] - d.cropT)
                return when (d.rotation) {
                    90 -> doubleArrayOf(chh - 1.0 - p[1], p[0])
                    180 -> doubleArrayOf(cw - 1.0 - p[0], chh - 1.0 - p[1])
                    270 -> doubleArrayOf(p[1], cw - 1.0 - p[0])
                    else -> p
                }
            }
            // 2. FILL_CENTER mapping onto this view
            val scale = maxOf(width.toFloat() / rw.toFloat(), height.toFloat() / rh.toFloat())
            val ox = (width - rw.toFloat() * scale) / 2f
            val oy = (height - rh.toFloat() * scale) / 2f
            val pts = corners.map { c ->
                val r = rot(c)
                floatArrayOf((r[0] * scale + ox).toFloat(), (r[1] * scale + oy).toFloat())
            }

            line.color = if (d.decoded) Color.rgb(61, 220, 132) else Color.rgb(255, 190, 70)
            val path = Path()
            // corners order: TL, TR, BL, BR -> polygon TL->TR->BR->BL
            path.moveTo(pts[0][0], pts[0][1])
            path.lineTo(pts[1][0], pts[1][1])
            path.lineTo(pts[3][0], pts[3][1])
            path.lineTo(pts[2][0], pts[2][1])
            path.close()
            canvas.drawPath(path, line)
            val labels = arrayOf("TL", "TR", "BL", "BR")
            for (i in pts.indices) {
                dot.color = roleColors[i]
                canvas.drawCircle(pts[i][0], pts[i][1], 14f, dot)
                canvas.drawText(labels[i], pts[i][0] + 18f, pts[i][1] - 12f, text)
            }
            if (d.caption.isNotEmpty()) {
                val topY = pts.minOf { it[1] }
                val leftX = pts.minOf { it[0] }
                canvas.drawText(d.caption, leftX, maxOf(topY - 20f, 40f), text)
            }
        }
    }

    private val analyzerExecutor = Executors.newSingleThreadExecutor()
    private lateinit var previewView: PreviewView
    private lateinit var arOverlay: ArOverlayView
    private lateinit var statusView: TextView
    private lateinit var resultCard: LinearLayout
    private lateinit var resultText: TextView
    private lateinit var openButton: Button
    private var debugOn = true
    private var lastBody: String? = null
    private var lastIsUrl = false
    @Volatile private var frozen = false

    private val permission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) startCamera() else {
            Toast.makeText(this, "Camera permission is required to scan", Toast.LENGTH_LONG).show()
            finish()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = FrameLayout(this)
        previewView = PreviewView(this)
        root.addView(previewView, FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT)
        arOverlay = ArOverlayView(this)
        root.addView(arOverlay, FrameLayout.LayoutParams.MATCH_PARENT,
            FrameLayout.LayoutParams.MATCH_PARENT)

        statusView = TextView(this).apply {
            setTextColor(Color.rgb(182, 255, 219))
            setBackgroundColor(Color.argb(160, 10, 12, 16))
            textSize = 12f
            typeface = android.graphics.Typeface.MONOSPACE
            setPadding(24, 12, 24, 12)
            text = "scanning…"
        }
        root.addView(statusView, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.START).apply { topMargin = 24; leftMargin = 24 })

        root.addView(Button(this).apply {
            text = "debug: on"
            textSize = 11f
            setOnClickListener {
                debugOn = !debugOn
                text = if (debugOn) "debug: on" else "debug: off"
                if (!debugOn) { arOverlay.data = null; arOverlay.invalidate() }
            }
        }, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP or Gravity.END).apply { topMargin = 24; rightMargin = 24 })

        resultCard = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.argb(235, 20, 24, 32))
            setPadding(40, 32, 40, 32)
            visibility = LinearLayout.GONE
        }
        resultText = TextView(this).apply {
            setTextColor(Color.WHITE)
            textSize = 15f
            setTextIsSelectable(true)
        }
        resultCard.addView(resultText)
        val buttons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        buttons.addView(Button(this).apply {
            text = "Copy"
            setOnClickListener {
                val cm = getSystemService(CLIPBOARD_SERVICE)
                    as android.content.ClipboardManager
                cm.setPrimaryClip(android.content.ClipData.newPlainText("PRISM-8", lastBody))
                Toast.makeText(context, "Copied", Toast.LENGTH_SHORT).show()
            }
        })
        openButton = Button(this).apply {
            text = "Open link"
            visibility = Button.GONE
            setOnClickListener {
                lastBody?.let {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(it)))
                    } catch (e: Exception) {
                        Toast.makeText(context, "No app can open this link",
                            Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
        buttons.addView(openButton)
        buttons.addView(Button(this).apply {
            text = "Scan again"
            setOnClickListener {
                frozen = false
                resultCard.visibility = LinearLayout.GONE
            }
        })
        resultCard.addView(buttons)
        root.addView(resultCard, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.BOTTOM))
        setContentView(root)

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA)
            == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            permission.launch(Manifest.permission.CAMERA)
        }
    }

    private fun startCamera() {
        val providerFuture = ProcessCameraProvider.getInstance(this)
        providerFuture.addListener({
            val provider = providerFuture.get()
            // Same 4:3 aspect for preview and analysis so the overlay's
            // FILL_CENTER mapping matches what PreviewView shows.
            val preview = Preview.Builder()
                .setTargetAspectRatio(AspectRatio.RATIO_4_3)
                .build().also { it.setSurfaceProvider(previewView.surfaceProvider) }
            val analysis = ImageAnalysis.Builder()
                .setTargetAspectRatio(AspectRatio.RATIO_4_3)
                .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_RGBA_8888)
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            analysis.setAnalyzer(analyzerExecutor) { proxy -> analyze(proxy) }
            this.analysis = analysis
            provider.unbindAll()
            val viewPort = previewView.viewPort
            if (viewPort != null) {
                // Shared ViewPort: CameraX guarantees matching crop rects, so
                // the overlay mapping is exact on every device.
                val group = androidx.camera.core.UseCaseGroup.Builder()
                    .setViewPort(viewPort)
                    .addUseCase(preview)
                    .addUseCase(analysis)
                    .build()
                provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, group)
            } else {
                provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA,
                    preview, analysis)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private var analysis: ImageAnalysis? = null

    private fun analyze(proxy: ImageProxy) {
        try {
            analyzeInner(proxy)
        } catch (t: Throwable) {
            // One bad frame must never kill the scan loop (SPEC 8: structured
            // failures, never crashes). Surface it and move on.
            try { proxy.close() } catch (ignored: Exception) {}
            runOnUiThread {
                if (!isDestroyed && !isFinishing) {
                    statusView.text = "decoder error: " + t.javaClass.simpleName
                }
            }
        }
    }

    private fun analyzeInner(proxy: ImageProxy) {
        proxy.use {
            if (frozen) return
            val plane = it.planes[0]
            val stride = plane.rowStride
            val buf = plane.buffer
            val w = it.width
            val h = it.height
            val rotation = it.imageInfo.rotationDegrees
            val crop = it.cropRect
            val pixels = IntArray(w * h)
            val row = ByteArray(stride)
            for (y in 0 until h) {
                buf.position(y * stride)
                buf.get(row, 0, minOf(stride, buf.remaining()))
                var i = y * w
                var o = 0
                for (x in 0 until w) {
                    val r = row[o].toInt() and 0xFF
                    val g = row[o + 1].toInt() and 0xFF
                    val b = row[o + 2].toInt() and 0xFF
                    pixels[i++] = (r shl 16) or (g shl 8) or b
                    o += 4
                }
            }
            val t0 = System.nanoTime()
            val (result, trace) = Photo.decodePhoto(RgbImage(w, h, pixels))
            val ms = (System.nanoTime() - t0) / 1_000_000
            // Freeze HERE on the analyzer thread: at most one result posts,
            // and the next frame observes it immediately (@Volatile).
            if (result.ok) frozen = true
            // Crop rect scaled into the decoder's (possibly downscaled) coords.
            val cs = if (w > 0) trace.imageWidth.toDouble() / w else 1.0

            runOnUiThread {
                if (isDestroyed || isFinishing) return@runOnUiThread
                if (debugOn) {
                    val caption = trace.s?.let { s ->
                        "V${(s - 21) / 8} ${s}×$s · ${"%.1f".format(java.util.Locale.US, trace.modulePx)} px/mod"
                    } ?: ""
                    arOverlay.data = if (trace.cornersImage != null) OverlayData(
                        trace.cornersImage, trace.imageWidth, trace.imageHeight,
                        rotation, result.ok, caption,
                        crop.left * cs, crop.top * cs,
                        crop.width() * cs, crop.height() * cs) else null
                    arOverlay.invalidate()
                    statusView.text = if (result.ok) {
                        "decoded ✓ · $ms ms" + (if (result.flags.isNotEmpty())
                            " · ${result.flags.joinToString()}" else "")
                    } else {
                        "${result.reason ?: "scanning"}" +
                            (trace.failStage?.let { st -> " @ $st" } ?: "") + " · $ms ms"
                    }
                } else {
                    statusView.text = if (result.ok) "decoded ✓" else "scanning…"
                }

                if (result.ok) {
                    lastIsUrl = result.ptype == Payload.TYPE_URL
                    lastBody = result.text
                        ?: result.body?.joinToString("") { b -> "%02x".format(b) }
                    val label = when (result.ptype) {
                        Payload.TYPE_URL -> "Link"
                        Payload.TYPE_WIFI -> "Wi-Fi"
                        Payload.TYPE_BYTES -> "Binary"
                        else -> "Text"
                    }
                    val wifi = result.wifi
                    val details = "V${result.version} @ ${result.ecc} · mask m${result.mask} · " +
                        "${result.body?.size ?: 0} bytes · " +
                        "${"%.1f".format(java.util.Locale.US, trace.modulePx)} px/module · $ms ms" +
                        (if (result.flags.isNotEmpty())
                            "\nflags: ${result.flags.joinToString()}" else "")
                    resultText.text = if (wifi != null) {
                        lastBody = wifi.password.toString(Charsets.UTF_8)
                        "Wi-Fi network: ${wifi.ssid.toString(Charsets.UTF_8)}\n" +
                            "Password: ${wifi.password.toString(Charsets.UTF_8)}" +
                            (if (wifi.hidden) "\n(hidden network)" else "") + "\n\n" + details
                    } else {
                        "$label\n$details\n\n$lastBody"
                    }
                    openButton.visibility = if (lastIsUrl) Button.VISIBLE else Button.GONE
                    resultCard.visibility = LinearLayout.VISIBLE
                }
            }
        }
    }

    override fun onDestroy() {
        analysis?.clearAnalyzer()
        super.onDestroy()
        analyzerExecutor.shutdown()
    }
}
