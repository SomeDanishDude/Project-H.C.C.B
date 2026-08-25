package app.prism8

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Home: two buttons. The decoder is the project; the UI stays out of its way. */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setBackgroundColor(Color.rgb(17, 17, 24))
            setPadding(48, 48, 48, 48)
        }
        root.addView(TextView(this).apply {
            text = "PRISM-8"
            textSize = 34f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        })
        root.addView(TextView(this).apply {
            text = "8 colors · 3 bits per module · no server, no expiry"
            textSize = 14f
            setTextColor(Color.rgb(160, 160, 176))
            gravity = Gravity.CENTER
            setPadding(0, 8, 0, 64)
        })
        fun bigButton(label: String, onClick: () -> Unit) = Button(this).apply {
            text = label
            textSize = 20f
            setPadding(32, 40, 32, 40)
            setOnClickListener { onClick() }
        }
        root.addView(bigButton("Scan a code") {
            startActivity(Intent(this, ScanActivity::class.java))
        }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT).apply { bottomMargin = 32 })
        root.addView(bigButton("Create a code") {
            startActivity(Intent(this, CreateActivity::class.java))
        }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT))
        setContentView(root)
    }
}
