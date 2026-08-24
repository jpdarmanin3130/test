package com.jpd.aadoctor

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import android.os.Handler
import android.os.Looper
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import java.io.File
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {

    private lateinit var results: LinearLayout
    private lateinit var btnRun: MaterialButton
    private lateinit var btnShare: MaterialButton
    private lateinit var btnCopy: MaterialButton
    private lateinit var btnUpdate: MaterialButton
    private lateinit var updateStatus: TextView
    private var lastReport: String = ""

    private val io = Executors.newSingleThreadExecutor()
    private val ui = Handler(Looper.getMainLooper())

    /** APK ya descargado y a la espera de que el usuario confirme la instalacion. */
    private var pendingApk: File? = null

    private val requestBluetooth =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) {
            runDiagnostics()
        }

    /**
     * Vuelve del ajuste "Instalar apps desconocidas".
     *
     * Solo se reanuda la instalacion si el permiso quedo concedido. Reintentar a ciegas
     * volvia a lanzar la misma pantalla de ajustes, asi que salir de ella sin conceder
     * dejaba al usuario atrapado en un bucle del que solo se sale matando la app.
     */
    private val returnFromInstallPermission =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
            val apk = pendingApk ?: return@registerForActivityResult
            if (canInstallPackages()) {
                launchInstaller(apk)
            } else {
                btnUpdate.isEnabled = true
                btnUpdate.text = "Reintentar instalacion"
                btnUpdate.setOnClickListener { launchInstaller(apk) }
                updateStatus.text =
                    "Sin ese permiso Android no deja abrir el instalador. El APK ya esta " +
                        "descargado: pulsa 'Reintentar instalacion' cuando quieras concederlo."
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        applyWindowInsets()

        results = findViewById(R.id.results)
        btnShare = findViewById(R.id.btnShare)
        btnUpdate = findViewById(R.id.btnUpdate)
        updateStatus = findViewById(R.id.updateStatus)

        updateStatus.text = "Version instalada: ${BuildConfig.VERSION_NAME}"
        btnUpdate.setOnClickListener { checkForUpdate() }

        btnRun = findViewById(R.id.btnRun)
        btnRun.setOnClickListener { ensurePermissionThenRun() }
        btnShare.setOnClickListener { shareReport() }
        btnCopy = findViewById(R.id.btnCopy)
        btnCopy.setOnClickListener { copyReport() }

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

    /**
     * Con targetSdk 35 Android 15 dibuja la ventana de borde a borde y deja de reservar
     * sitio para las barras del sistema. Sin esto el titulo queda tapado por la barra de
     * estado y el ultimo boton por la barra de navegacion.
     */
    private fun applyWindowInsets() {
        val root = findViewById<View>(R.id.root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val bars = insets.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
            )
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            insets
        }
        ViewCompat.requestApplyInsets(root)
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

    /**
     * El diagnostico consulta PackageManager, AudioManager y Bluetooth. En frio eso tarda
     * lo suficiente como para congelar la interfaz, asi que se hace fuera del hilo
     * principal. Y se envuelve entero: antes, cualquier excepcion inesperada de un
     * servicio del sistema tumbaba la app y el usuario se quedaba sin informe alguno.
     */
    private fun runDiagnostics() {
        btnRun.isEnabled = false
        btnShare.isEnabled = false
        btnCopy.isEnabled = false
        results.removeAllViews()
        results.addView(sectionHeader("Midiendo el estado del sistema..."))

        io.execute {
            val findings = try {
                Diagnostics.run(this)
            } catch (t: Throwable) {
                listOf(
                    Finding(
                        "El diagnostico no pudo completarse",
                        "Una comprobacion fallo de forma inesperada:\n\n" +
                            "${t.javaClass.simpleName}: ${t.message ?: "sin detalle"}\n\n" +
                            "Comparte este informe para que quede constancia del fallo.",
                        Level.PROBLEM
                    )
                )
            }
            ui.post { renderFindings(findings) }
        }
    }

    private fun renderFindings(findings: List<Finding>) {
        btnRun.isEnabled = true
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
        btnCopy.isEnabled = true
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
            FixAction.OPEN_WA_DETAILS ->
                openAppDetails(Diagnostics.whatsappPackage(this) ?: Diagnostics.PKG_WA)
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

    /** Copia el informe al portapapeles: mas comodo que compartir para pegarlo en un chat. */
    private fun copyReport() {
        if (lastReport.isBlank()) return
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("AA Doctor - informe", lastReport))
        Toast.makeText(this, "Informe copiado al portapapeles", Toast.LENGTH_SHORT).show()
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

    // ------------------------------------------------------------------ updates

    private fun checkForUpdate() {
        btnUpdate.isEnabled = false
        updateStatus.text = "Buscando actualizacion..."
        io.execute {
            val result = Updater.check(BuildConfig.VERSION_CODE)
            ui.post {
                btnUpdate.isEnabled = true
                when (result) {
                    is Updater.Check.UpToDate -> {
                        updateStatus.text =
                            "Estas en la ultima version (${BuildConfig.VERSION_NAME})."
                        btnUpdate.text = "Buscar actualizacion"
                        btnUpdate.setOnClickListener { checkForUpdate() }
                    }
                    is Updater.Check.Failed -> {
                        updateStatus.text = "No se pudo comprobar: ${result.reason}\n" +
                            "Revisa la conexion y vuelve a intentarlo."
                        btnUpdate.text = "Reintentar"
                        btnUpdate.setOnClickListener { checkForUpdate() }
                    }
                    is Updater.Check.Available -> {
                        val r = result.release
                        val summary = Updater.changeSummary(r.notes)
                        updateStatus.text = "Hay una version nueva: ${r.tag} " +
                            "(${Updater.humanSize(r.sizeBytes)}).\n" +
                            "Tienes la ${BuildConfig.VERSION_NAME}." +
                            (summary?.let { "\n\nNovedades:\n$it" } ?: "")
                        btnUpdate.text = "Descargar e instalar"
                        btnUpdate.setOnClickListener { downloadAndInstall(r) }
                    }
                }
            }
        }
    }

    private fun downloadAndInstall(release: Updater.Release) {
        btnUpdate.isEnabled = false
        updateStatus.text = "Descargando ${release.tag}..."
        io.execute {
            try {
                val apk = Updater.download(this, release) { pct ->
                    ui.post {
                        updateStatus.text =
                            if (pct >= 0) "Descargando ${release.tag}... $pct%"
                            else "Descargando ${release.tag}..."
                    }
                }
                ui.post {
                    btnUpdate.isEnabled = true
                    updateStatus.text = "Descarga completa. Confirma la instalacion."
                    pendingApk = apk
                    launchInstaller(apk)
                }
            } catch (e: Exception) {
                ui.post {
                    btnUpdate.isEnabled = true
                    updateStatus.text =
                        "Fallo la descarga: ${e.message ?: e.javaClass.simpleName}"
                    btnUpdate.text = "Reintentar"
                    btnUpdate.setOnClickListener { downloadAndInstall(release) }
                }
            }
        }
    }

    private fun canInstallPackages(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O || packageManager.canRequestPackageInstalls()

    /**
     * Android exige que el usuario autorice a esta app como origen de instalacion, y
     * despues confirme en el dialogo del sistema. Ninguna app puede saltarse eso sin
     * root; lo unico que se evita aqui es tener que buscar y abrir el archivo a mano.
     */
    private fun launchInstaller(apk: File) {
        if (!canInstallPackages()) {
            updateStatus.text = "Autoriza a AA Doctor a instalar apps y se reanudara sola."
            val intent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:$packageName")
            )
            try {
                returnFromInstallPermission.launch(intent)
            } catch (_: Exception) {
                Toast.makeText(
                    this,
                    "Concede 'Instalar apps desconocidas' a AA Doctor en Ajustes",
                    Toast.LENGTH_LONG
                ).show()
            }
            return
        }

        try {
            startActivity(Updater.installIntent(this, apk))
            pendingApk = null
        } catch (e: Exception) {
            updateStatus.text = "No se pudo abrir el instalador: " +
                "${e.message ?: e.javaClass.simpleName}\n" +
                "En Samsung, desactiva Auto Blocker en Ajustes -> Seguridad y privacidad."
        }
    }

    override fun onDestroy() {
        io.shutdownNow()
        super.onDestroy()
    }
}
