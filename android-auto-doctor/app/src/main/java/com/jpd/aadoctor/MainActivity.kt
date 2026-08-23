package com.jpd.aadoctor

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView

class MainActivity : AppCompatActivity() {

    private lateinit var results: LinearLayout
    private lateinit var btnShare: MaterialButton
    private var lastReport: String = ""

    private val requestBluetooth =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) {
            runDiagnostics()
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        results = findViewById(R.id.results)
        btnShare = findViewById(R.id.btnShare)

        findViewById<MaterialButton>(R.id.btnRun).setOnClickListener { ensurePermissionThenRun() }
        btnShare.setOnClickListener { shareReport() }

        findViewById<MaterialButton>(R.id.btnBt).setOnClickListener {
            safeStart(Intent(Settings.ACTION_BLUETOOTH_SETTINGS))
        }
        findViewById<MaterialButton>(R.id.btnYtm).setOnClickListener {
            openAppDetails(Diagnostics.PKG_YTM)
        }
        findViewById<MaterialButton>(R.id.btnAa).setOnClickListener {
            openAppDetails(Diagnostics.PKG_AA)
        }
        findViewById<MaterialButton>(R.id.btnBatt).setOnClickListener {
            safeStart(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    private fun ensurePermissionThenRun() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.BLUETOOTH_CONNECT) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            requestBluetooth.launch(Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            runDiagnostics()
        }
    }

    private fun runDiagnostics() {
        val findings = Diagnostics.run(this)
        lastReport = Diagnostics.toPlainText(findings)

        results.removeAllViews()
        results.addView(sectionHeader("Resultado - ${Diagnostics.timestamp()}"))

        val problems = findings.count { it.level == Level.PROBLEM }
        val warnings = findings.count { it.level == Level.WARN }
        results.addView(
            summaryCard(
                when {
                    problems > 0 ->
                        "$problems causa(s) confirmada(s) y $warnings aviso(s).\n\n" +
                            "Baja y trabaja las tarjetas rojas de arriba abajo. Cada una trae los " +
                            "pasos exactos y un boton que abre la pantalla correcta. Despues de " +
                            "cada arreglo vuelve aqui y pulsa 'Ejecutar diagnostico' otra vez: la " +
                            "tarjeta debe ponerse verde."
                    warnings > 0 ->
                        "Sin causas confirmadas, $warnings aviso(s) a revisar.\n\n" +
                            "Si el problema de los audios de WhatsApp sigue, repite esta captura " +
                            "DENTRO del auto con Android Auto conectado."
                    else ->
                        "Nada anomalo en esta captura.\n\n" +
                            "Si es una captura hecha en casa, no concluye nada sobre el auto: " +
                            "repitela conectado."
                },
                if (problems > 0) Level.PROBLEM else if (warnings > 0) Level.WARN else Level.OK
            )
        )

        findings.forEach { results.addView(findingCard(it)) }
        btnShare.isEnabled = true
    }

    private fun sectionHeader(text: String): TextView = TextView(this).apply {
        this.text = text
        textSize = 18f
        setTypeface(typeface, android.graphics.Typeface.BOLD)
        setPadding(0, dp(18), 0, dp(8))
    }

    private fun summaryCard(text: String, level: Level): MaterialCardView =
        findingCard(Finding("Resumen", text, level))

    private fun findingCard(finding: Finding): MaterialCardView {
        val card = MaterialCardView(this).apply {
            radius = dp(12).toFloat()
            strokeWidth = dp(1)
            strokeColor = ContextCompat.getColor(this@MainActivity, colorFor(finding.level))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { setMargins(0, 0, 0, dp(10)) }
        }

        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(14), dp(12), dp(14), dp(12))
        }

        val badge = TextView(this).apply {
            text = badgeFor(finding.level)
            textSize = 11f
            gravity = Gravity.START
            setTextColor(ContextCompat.getColor(this@MainActivity, colorFor(finding.level)))
            setTypeface(typeface, android.graphics.Typeface.BOLD)
        }

        val title = TextView(this).apply {
            text = finding.title
            textSize = 16f
            setTypeface(typeface, android.graphics.Typeface.BOLD)
            setPadding(0, dp(2), 0, dp(4))
        }

        val detail = TextView(this).apply {
            text = finding.detail
            textSize = 14f
            setLineSpacing(dp(2).toFloat(), 1f)
        }

        box.addView(badge)
        box.addView(title)
        box.addView(detail)

        finding.fix?.let { fixText ->
            box.addView(TextView(this).apply {
                text = "COMO ARREGLARLO"
                textSize = 11f
                setTypeface(typeface, android.graphics.Typeface.BOLD)
                setPadding(0, dp(12), 0, dp(4))
            })
            box.addView(TextView(this).apply {
                text = fixText
                textSize = 14f
                setLineSpacing(dp(3).toFloat(), 1f)
            })
        }

        if (finding.action != FixAction.NONE) {
            box.addView(MaterialButton(this, null, com.google.android.material.R.attr.materialButtonOutlinedStyle).apply {
                text = finding.actionLabel ?: "Abrir ajustes"
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { topMargin = dp(10) }
                setOnClickListener { runFixAction(finding.action) }
            })
        }

        card.addView(box)
        return card
    }

    /** Lleva a la pantalla de ajustes concreta. No cambia nada por su cuenta. */
    private fun runFixAction(action: FixAction) {
        when (action) {
            FixAction.NONE -> Unit
            FixAction.OPEN_YTM_DETAILS -> openAppDetails(Diagnostics.PKG_YTM)
            FixAction.OPEN_AA_DETAILS -> openAppDetails(Diagnostics.PKG_AA)
            FixAction.OPEN_BLUETOOTH -> safeStart(Intent(Settings.ACTION_BLUETOOTH_SETTINGS))
            FixAction.OPEN_SOUND_SETTINGS -> safeStart(Intent(Settings.ACTION_SOUND_SETTINGS))
            FixAction.OPEN_BATTERY_OPTIMIZATION ->
                safeStart(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
            FixAction.OPEN_YTM_STORE -> openStore(Diagnostics.PKG_YTM)
            FixAction.OPEN_AA_APP -> openApp(Diagnostics.PKG_AA)
        }
    }

    private fun openStore(pkg: String) {
        val market = Intent(Intent.ACTION_VIEW, Uri.parse("market://details?id=$pkg"))
        try {
            startActivity(market)
        } catch (_: Exception) {
            safeStart(
                Intent(
                    Intent.ACTION_VIEW,
                    Uri.parse("https://play.google.com/store/apps/details?id=$pkg")
                )
            )
        }
    }

    /** Android Auto moderno no siempre expone icono de lanzador; si no, cae en su ficha. */
    private fun openApp(pkg: String) {
        val launch = packageManager.getLaunchIntentForPackage(pkg)
        if (launch != null) {
            try {
                startActivity(launch)
                return
            } catch (_: Exception) {
                // cae al detalle de la app
            }
        }
        Toast.makeText(
            this,
            "Android Auto no tiene icono propio: se abre su ficha de ajustes",
            Toast.LENGTH_LONG
        ).show()
        openAppDetails(pkg)
    }

    private fun badgeFor(level: Level): String = when (level) {
        Level.OK -> "CORRECTO"
        Level.INFO -> "DATO"
        Level.WARN -> "AVISO"
        Level.PROBLEM -> "PROBLEMA"
    }

    private fun colorFor(level: Level): Int = when (level) {
        Level.OK -> R.color.lvl_ok
        Level.INFO -> R.color.lvl_info
        Level.WARN -> R.color.lvl_warn
        Level.PROBLEM -> R.color.lvl_problem
    }

    private fun shareReport() {
        if (lastReport.isBlank()) return
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_SUBJECT, "AA Doctor - informe")
            putExtra(Intent.EXTRA_TEXT, lastReport)
        }
        startActivity(Intent.createChooser(intent, "Compartir informe"))
    }

    private fun openAppDetails(pkg: String) {
        val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS).apply {
            data = Uri.fromParts("package", pkg, null)
        }
        if (!safeStart(intent)) {
            Toast.makeText(this, "No encuentro esa app en este perfil", Toast.LENGTH_SHORT).show()
        }
    }

    private fun safeStart(intent: Intent): Boolean = try {
        startActivity(intent)
        true
    } catch (_: Exception) {
        Toast.makeText(this, "No se pudo abrir esa pantalla de ajustes", Toast.LENGTH_SHORT).show()
        false
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()
}
