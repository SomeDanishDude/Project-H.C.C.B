package app.prism8

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Color
import android.os.Bundle
import android.text.InputType
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.CheckBox
import android.widget.Toast
import prism8.Ecc
import prism8.Encode
import prism8.Layout
import prism8.Palette
import prism8.Payload

/** Create screen: encoder + renderer, for screen-to-screen sharing. */
class CreateActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.rgb(17, 17, 24))
            setPadding(40, 40, 40, 40)
        }

        val input = EditText(this).apply {
            hint = "Text or URL to encode"
            setHintTextColor(Color.rgb(120, 120, 136))
            setTextColor(Color.WHITE)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            minLines = 2
        }
        root.addView(input)

        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        val eccSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@CreateActivity,
                android.R.layout.simple_spinner_dropdown_item,
                listOf("ECC M (default)", "ECC L (screen only)", "ECC H (print)"))
        }
        row.addView(eccSpinner, LinearLayout.LayoutParams(0,
            ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        root.addView(row)

        val bwMode = CheckBox(this).apply {
            text = "B/W printer mode (tone-safe grays, ECC H)"
            setTextColor(Color.rgb(200, 200, 216))
        }
        root.addView(bwMode)

        val imageView = ImageView(this).apply {
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
        }
        val info = TextView(this).apply {
            setTextColor(Color.rgb(160, 160, 176))
            textSize = 13f
            setPadding(0, 16, 0, 0)
        }

        root.addView(Button(this).apply {
            text = "Generate"
            setOnClickListener {
                val body = input.text.toString().toByteArray(Charsets.UTF_8)
                if (body.isEmpty()) {
                    Toast.makeText(context, "Type something first", Toast.LENGTH_SHORT).show()
                    return@setOnClickListener
                }
                val ecc = if (bwMode.isChecked) Ecc.H else when (eccSpinner.selectedItemPosition) {
                    1 -> Ecc.L
                    2 -> Ecc.H
                    else -> Ecc.M
                }
                val text = input.text.toString()
                val ptype = if (text.startsWith("http://") || text.startsWith("https://"))
                    Payload.TYPE_URL else Payload.TYPE_TEXT
                try {
                    val result = Encode.encode(body, ptype, null, ecc)
                    imageView.setImageBitmap(render(result.matrix, result.side,
                        gray = bwMode.isChecked))
                    info.text = "V${result.version} (${result.side}×${result.side}) @ $ecc, " +
                        "mask m${result.mask}, ${body.size} bytes"
                } catch (e: IllegalArgumentException) {
                    Toast.makeText(context, e.message, Toast.LENGTH_LONG).show()
                }
            }
        })

        val scroll = ScrollView(this)
        val inner = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        inner.addView(imageView)
        inner.addView(info)
        scroll.addView(inner)
        root.addView(scroll)
        setContentView(root)
    }

    companion object {
        // Tone-safe gray per palette index (rank order = decoder's
        // GRAY_LUMA_ORDER; values mirror core-py render.GRAY_PRINT_LEVELS).
        private val GRAY_LUT = intArrayOf(0, 61, 142, 169, 88, 115, 196, 255)
    }

    /** Module matrix -> Bitmap: integer scale + the mandatory quiet zone. */
    private fun render(matrix: ByteArray, side: Int, scale: Int = 24, quiet: Int = 4,
                       gray: Boolean = false): Bitmap {
        val total = (side + 2 * quiet) * scale
        val bmp = Bitmap.createBitmap(total, total, Bitmap.Config.ARGB_8888)
        bmp.eraseColor(Color.WHITE)
        val px = IntArray(scale)
        for (y in 0 until side) {
            for (x in 0 until side) {
                val idx = matrix[y * side + x].toInt()
                val color = if (gray) {
                    val g = GRAY_LUT[idx]
                    0xFF000000.toInt() or (g shl 16) or (g shl 8) or g
                } else 0xFF000000.toInt() or Palette.RGB[idx]
                java.util.Arrays.fill(px, color)
                for (sy in 0 until scale) {
                    bmp.setPixels(px, 0, scale,
                        (quiet + x) * scale, (quiet + y) * scale + sy, scale, 1)
                }
            }
        }
        return bmp
    }
}
