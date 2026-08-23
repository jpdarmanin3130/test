package com.jpd.aadoctor

import android.Manifest
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioDeviceInfo
import android.media.AudioManager
import android.os.Build
import android.os.PowerManager
import android.os.Process
import android.os.UserManager
import androidx.core.content.ContextCompat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

enum class Level { OK, INFO, WARN, PROBLEM }

data class Finding(
    val title: String,
    val detail: String,
    val level: Level
)

/**
 * Diagnostico de solo lectura. Esta clase NO modifica ningun ajuste del sistema:
 * Android no permite que una app de terceros toque la configuracion de Android Auto,
 * los perfiles Bluetooth ni el enrutamiento de audio de otra app. Lo que si puede
 * hacer es MEDIR el estado real y senalar cual de las causas posibles es la real.
 */
object Diagnostics {

    const val PKG_YTM = "com.google.android.apps.youtube.music"
    const val PKG_AA = "com.google.android.projection.gearhead"
    const val PKG_WA = "com.whatsapp"
    const val PKG_WAB = "com.whatsapp.w4b"

    private const val MEDIA_BROWSER_ACTION = "android.media.browse.MediaBrowserService"

    fun run(ctx: Context): List<Finding> {
        val out = mutableListOf<Finding>()
        out += deviceInfo(ctx)
        out += youtubeMusicChecks(ctx)
        out += androidAutoChecks(ctx)
        out += audioRouteChecks(ctx)
        out += whatsappChecks(ctx)
        return out
    }

    // ---------------------------------------------------------------- device

    private fun deviceInfo(ctx: Context): List<Finding> {
        val f = mutableListOf<Finding>()
        f += Finding(
            "Dispositivo",
            "${Build.MANUFACTURER} ${Build.MODEL}\n" +
                "Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})\n" +
                "Build ${Build.DISPLAY}",
            Level.INFO
        )

        try {
            val um = ctx.getSystemService(Context.USER_SERVICE) as UserManager
            val serial = um.getSerialNumberForUser(Process.myUserHandle())
            if (serial != 0L) {
                f += Finding(
                    "Perfil de usuario secundario",
                    "Esta app no se esta ejecutando en el perfil principal (serial $serial).\n\n" +
                        "Android Auto solo ve las apps del perfil principal. Si instalaste el " +
                        "diagnostico dentro de Carpeta Segura, los resultados sobre otras apps " +
                        "no seran fiables: instalalo en el perfil normal.",
                    Level.WARN
                )
            }
        } catch (_: Exception) {
            // informativo, no critico
        }
        return f
    }

    // -------------------------------------------------------- YouTube Music

    private fun youtubeMusicChecks(ctx: Context): List<Finding> {
        val f = mutableListOf<Finding>()
        val pm = ctx.packageManager
        val info = try { pm.getPackageInfo(PKG_YTM, 0) } catch (_: Exception) { null }

        if (info == null) {
            f += Finding(
                "YouTube Music: NO DETECTADA",
                "El sistema no encuentra $PKG_YTM desde este perfil.\n\n" +
                    "Si la tienes instalada, esta dentro de Carpeta Segura o de un perfil " +
                    "secundario. Android Auto solo ve las apps del perfil principal, asi que " +
                    "mientras siga ahi el icono nunca va a aparecer en el auto.\n\n" +
                    "Solucion: instala YouTube Music en el perfil normal, fuera de Carpeta Segura.",
                Level.PROBLEM
            )
            return f
        }

        f += Finding("YouTube Music instalada", "Version ${info.versionName ?: "desconocida"}", Level.OK)

        val appInfo = info.applicationInfo
        if (appInfo != null && !appInfo.enabled) {
            f += Finding(
                "YouTube Music DESACTIVADA",
                "La app esta deshabilitada a nivel de sistema. Una app deshabilitada nunca " +
                    "aparece en Android Auto.\n\n" +
                    "Solucion: Ajustes -> Aplicaciones -> YouTube Music -> Activar.",
                Level.PROBLEM
            )
        }

        // ---- La comprobacion decisiva ----
        val browsers = mediaBrowserPackages(ctx)
        if (browsers.contains(PKG_YTM)) {
            f += Finding(
                "Servicio de medios: REGISTRADO",
                "YouTube Music expone correctamente MediaBrowserService.\n\n" +
                    "Esto significa que Android Auto SI es capaz de verla. Por lo tanto el icono " +
                    "ausente no es culpa de la app: es configuracion. Mira abajo el estado de la " +
                    "bateria, y revisa el checkbox en 'Personalizar el lanzador de aplicaciones'.",
                Level.OK
            )
        } else {
            f += Finding(
                "CAUSA ENCONTRADA: sin MediaBrowserService",
                "YouTube Music esta instalada pero NO registra el servicio " +
                    "'$MEDIA_BROWSER_ACTION'.\n\n" +
                    "Sin ese servicio Android Auto no puede mostrarla NUNCA, hagas lo que hagas " +
                    "en los ajustes. Ningun checkbox lo arregla.\n\n" +
                    "Esto pasa con builds modificadas (ReVanced, 'Premium' de terceros) o con una " +
                    "instalacion corrupta.\n\n" +
                    "Solucion: desinstala esta version e instala YouTube Music oficial desde Play Store.",
                Level.PROBLEM
            )
        }

        // ---- Origen de instalacion ----
        f += when (val inst = installerOf(ctx, PKG_YTM)) {
            "com.android.vending" ->
                Finding("Origen de instalacion", "Play Store (correcto)", Level.OK)
            "com.sec.android.app.samsungapps" ->
                Finding("Origen de instalacion", "Galaxy Store (correcto)", Level.OK)
            null ->
                Finding(
                    "Origen de instalacion: sideload",
                    "No hay tienda registrada como instaladora: el APK se instalo suelto.\n\n" +
                        "Las builds no oficiales de YouTube Music no funcionan con Android Auto.",
                    Level.WARN
                )
            else ->
                Finding(
                    "Origen de instalacion: $inst",
                    "No fue instalada desde Play Store ni Galaxy Store. Si es una build de " +
                        "terceros, Android Auto no la va a aceptar.",
                    Level.WARN
                )
        }

        // ---- Bateria / suspension profunda ----
        f += if (isBatteryExempt(ctx, PKG_YTM)) {
            Finding(
                "Optimizacion de bateria",
                "YouTube Music esta exenta (Sin restricciones). Correcto.",
                Level.OK
            )
        } else {
            Finding(
                "Optimizacion de bateria activa",
                "YouTube Music NO esta exenta de la optimizacion de bateria.\n\n" +
                    "En Samsung esto es la causa numero uno de que el icono aparezca y desaparezca: " +
                    "la suspension profunda mata su servicio de medios y Android Auto deja de verla.\n\n" +
                    "Solucion: Ajustes -> Aplicaciones -> YouTube Music -> Bateria -> Sin restricciones. " +
                    "Y en Ajustes -> Bateria -> Limites de uso en segundo plano, sacala de las listas " +
                    "de suspension.",
                Level.WARN
            )
        }

        f += Finding(
            "Apps de musica que Android Auto puede ver",
            if (browsers.isEmpty()) {
                "Ninguna detectada. Eso es anormal e indica un problema mas amplio."
            } else {
                browsers.joinToString("\n") { "- ${labelOf(ctx, it)}  ($it)" }
            },
            Level.INFO
        )

        return f
    }

    // --------------------------------------------------------- Android Auto

    private fun androidAutoChecks(ctx: Context): List<Finding> {
        val f = mutableListOf<Finding>()
        val info = try { ctx.packageManager.getPackageInfo(PKG_AA, 0) } catch (_: Exception) { null }

        if (info == null) {
            f += Finding(
                "Android Auto: NO DETECTADA",
                "No encuentro $PKG_AA en este perfil. Instalala desde Play Store.",
                Level.PROBLEM
            )
            return f
        }

        val v = info.versionName ?: "desconocida"
        f += Finding("Android Auto instalada", "Version $v", Level.INFO)

        val parts = v.split(".")
        val major = parts.getOrNull(0)?.toIntOrNull()
        val minor = parts.getOrNull(1)?.toIntOrNull()
        if (major == 16 && (minor == 4 || minor == 5)) {
            f += Finding(
                "Version afectada por el bug de notas de voz",
                "Android Auto $v cae en el rango 16.4 / 16.5, que rompio la reproduccion de notas " +
                    "de voz de WhatsApp: la barra de progreso avanza y no sale audio por ningun lado.\n\n" +
                    "Es un fallo de Google, no de tu configuracion.\n\n" +
                    "Solucion: actualiza a la ultima version. Si sigue igual, Ajustes -> Aplicaciones " +
                    "-> Android Auto -> menu -> Desinstalar actualizaciones, y deja que se actualice de nuevo.",
                Level.PROBLEM
            )
        }
        return f
    }

    // ------------------------------------------------------------ audio route

    private fun audioRouteChecks(ctx: Context): List<Finding> {
        val f = mutableListOf<Finding>()
        val am = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        val devices = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS)

        f += Finding(
            "Salidas de audio activas en este momento",
            if (devices.isEmpty()) {
                "Ninguna."
            } else {
                devices.joinToString("\n") { d ->
                    val name = d.productName?.toString()?.takeIf { it.isNotBlank() } ?: "sin nombre"
                    "- ${audioTypeName(d.type)}  ($name)"
                }
            },
            Level.INFO
        )

        val hasA2dp = devices.any { it.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP }
        val hasSco = devices.any { it.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO }
        val hasUsb = devices.any {
            it.type == AudioDeviceInfo.TYPE_USB_DEVICE || it.type == AudioDeviceInfo.TYPE_USB_HEADSET
        }

        when {
            hasA2dp -> f += Finding(
                "Ruta multimedia al auto: DISPONIBLE (A2DP)",
                "Hay una salida Bluetooth multimedia activa, asi que el audio de WhatsApp SI tiene " +
                    "por donde salir hacia el auto.\n\n" +
                    "Si aun asi no se escucha, la causa esta mas abajo: revisa el volumen multimedia " +
                    "y el modo de audio.",
                Level.OK
            )

            hasSco -> f += Finding(
                "CAUSA ENCONTRADA: solo ruta de llamada (SCO), sin A2DP",
                "Hay Bluetooth conectado, pero UNICAMENTE con el perfil de llamadas. El perfil " +
                    "multimedia (A2DP) no esta activo.\n\n" +
                    "Es exactamente lo que ocurre con Android Auto inalambrico: la sesion se muda a " +
                    "Wi-Fi y libera el A2DP. Y como WhatsApp no es una app de medios de Android Auto, " +
                    "su audio no tiene ninguna ruta hacia los parlantes.\n\n" +
                    "No hay ajuste que arregle esto: la ruta no existe.\n\n" +
                    "Lo que si funciona: deja que Android Auto lea el mensaje. Toca la notificacion " +
                    "en la pantalla del auto, o di 'Hey Google, reproduce mis mensajes'.",
                Level.PROBLEM
            )

            else -> f += Finding(
                "Sin salida Bluetooth ahora mismo",
                "No detecto ninguna salida de audio Bluetooth.\n\n" +
                    "Si estas en casa esto es normal y no significa nada. La medicion que importa " +
                    "es la que hagas DENTRO del auto, con Android Auto ya conectado. Repite el " +
                    "diagnostico ahi.",
                Level.WARN
            )
        }

        if (hasUsb) {
            f += Finding(
                "Salida USB detectada",
                "Hay una salida de audio por USB. Estas en Android Auto por cable, o con un DAC conectado.",
                Level.INFO
            )
        }

        val volMusic = am.getStreamVolume(AudioManager.STREAM_MUSIC)
        val maxMusic = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        f += if (volMusic == 0) {
            Finding(
                "Volumen multimedia en CERO",
                "El canal multimedia esta en 0 de $maxMusic.\n\n" +
                    "Android mantiene un volumen separado por canal y por dispositivo de salida: " +
                    "puedes tener el volumen del auto alto y el multimedia del telefono en cero. " +
                    "Subelo mientras la nota de voz esta sonando.",
                Level.PROBLEM
            )
        } else {
            Finding("Volumen multimedia", "$volMusic de $maxMusic", Level.OK)
        }

        val volCall = am.getStreamVolume(AudioManager.STREAM_VOICE_CALL)
        val maxCall = am.getStreamMaxVolume(AudioManager.STREAM_VOICE_CALL)
        f += Finding("Volumen de llamada", "$volCall de $maxCall", Level.INFO)

        f += when (am.mode) {
            AudioManager.MODE_IN_COMMUNICATION -> Finding(
                "Modo de audio: COMUNICACION",
                "El sistema esta en modo llamada.\n\n" +
                    "Si capturaste esto mientras reproducias una nota de voz, entonces WhatsApp la " +
                    "esta mandando al AURICULAR por el sensor de proximidad, no al canal multimedia. " +
                    "Por eso no sale por el auto.\n\n" +
                    "Solucion: saca el telefono del bolsillo, no lo dejes boca abajo y no tapes la " +
                    "parte superior de la pantalla al darle play.",
                Level.PROBLEM
            )
            AudioManager.MODE_IN_CALL -> Finding(
                "Modo de audio: EN LLAMADA",
                "Hay una llamada activa. Repite el diagnostico sin llamada en curso.",
                Level.INFO
            )
            else -> Finding(
                "Modo de audio: NORMAL",
                "El audio se esta enrutando por el canal multimedia. Correcto.",
                Level.OK
            )
        }

        f += bluetoothProfiles(ctx)
        return f
    }

    private fun bluetoothProfiles(ctx: Context): Finding {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.BLUETOOTH_CONNECT) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            return Finding(
                "Bluetooth: falta el permiso",
                "Concede el permiso de 'dispositivos cercanos' para poder leer el estado de los " +
                    "perfiles y la lista de equipos emparejados.",
                Level.WARN
            )
        }

        return try {
            val bm = ctx.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager
            val adapter = bm.adapter
                ?: return Finding("Bluetooth", "El dispositivo no tiene adaptador Bluetooth.", Level.WARN)

            if (!adapter.isEnabled) {
                return Finding(
                    "Bluetooth apagado",
                    "Enciende el Bluetooth y repite el diagnostico dentro del auto.",
                    Level.WARN
                )
            }

            val a2dp = adapter.getProfileConnectionState(BluetoothProfile.A2DP)
            val headset = adapter.getProfileConnectionState(BluetoothProfile.HEADSET)
            val bonded = adapter.bondedDevices
            val bondedText = if (bonded.isEmpty()) {
                "(ninguno)"
            } else {
                bonded.joinToString("\n") { "- ${it.name ?: it.address}" }
            }

            Finding(
                "Perfiles Bluetooth",
                "A2DP (audio multimedia): ${profileStateName(a2dp)}\n" +
                    "HEADSET/HFP (llamadas): ${profileStateName(headset)}\n\n" +
                    "Equipos emparejados:\n$bondedText",
                if (a2dp == BluetoothProfile.STATE_CONNECTED) Level.OK else Level.INFO
            )
        } catch (e: SecurityException) {
            Finding("Bluetooth", "Permiso denegado por el sistema: ${e.message}", Level.WARN)
        } catch (e: Exception) {
            Finding("Bluetooth", "No se pudo leer el estado: ${e.message}", Level.WARN)
        }
    }

    // ---------------------------------------------------------------- WhatsApp

    private fun whatsappChecks(ctx: Context): List<Finding> {
        val f = mutableListOf<Finding>()
        val pm = ctx.packageManager
        val pkg = listOf(PKG_WA, PKG_WAB).firstOrNull { isInstalled(pm, it) }

        if (pkg == null) {
            f += Finding("WhatsApp: no detectada", "No encuentro WhatsApp en este perfil.", Level.WARN)
            return f
        }

        val info = try { pm.getPackageInfo(pkg, 0) } catch (_: Exception) { null }
        f += Finding("WhatsApp instalada", "Version ${info?.versionName ?: "desconocida"}  ($pkg)", Level.INFO)

        f += Finding(
            "Por que WhatsApp no suena por el auto",
            "WhatsApp no es una app de medios de Android Auto: no aparece en el lanzador del auto " +
                "y su audio NO viaja por el canal de Android Auto.\n\n" +
                "Para que una nota de voz salga por los parlantes tiene que ir por Bluetooth A2DP. " +
                "Mira arriba si A2DP esta disponible: ese dato, medido dentro del auto, decide si el " +
                "problema tiene arreglo o no.\n\n" +
                "Ruta que siempre funciona: no le des play en la app. Toca la notificacion en la " +
                "pantalla del auto, o di 'Hey Google, reproduce mis mensajes'.",
            Level.INFO
        )
        return f
    }

    // ------------------------------------------------------------------ utils

    private fun mediaBrowserPackages(ctx: Context): List<String> = try {
        ctx.packageManager
            .queryIntentServices(Intent(MEDIA_BROWSER_ACTION), 0)
            .map { it.serviceInfo.packageName }
            .distinct()
            .sorted()
    } catch (_: Exception) {
        emptyList()
    }

    private fun isInstalled(pm: PackageManager, pkg: String): Boolean = try {
        pm.getPackageInfo(pkg, 0); true
    } catch (_: Exception) {
        false
    }

    private fun installerOf(ctx: Context, pkg: String): String? = try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            ctx.packageManager.getInstallSourceInfo(pkg).installingPackageName
        } else {
            @Suppress("DEPRECATION")
            ctx.packageManager.getInstallerPackageName(pkg)
        }
    } catch (_: Exception) {
        null
    }

    private fun isBatteryExempt(ctx: Context, pkg: String): Boolean = try {
        val pw = ctx.getSystemService(Context.POWER_SERVICE) as PowerManager
        pw.isIgnoringBatteryOptimizations(pkg)
    } catch (_: Exception) {
        false
    }

    private fun labelOf(ctx: Context, pkg: String): String = try {
        val ai = ctx.packageManager.getApplicationInfo(pkg, 0)
        ctx.packageManager.getApplicationLabel(ai).toString()
    } catch (_: Exception) {
        pkg
    }

    private fun profileStateName(state: Int): String = when (state) {
        BluetoothProfile.STATE_CONNECTED -> "CONECTADO"
        BluetoothProfile.STATE_CONNECTING -> "conectando"
        BluetoothProfile.STATE_DISCONNECTING -> "desconectando"
        BluetoothProfile.STATE_DISCONNECTED -> "DESCONECTADO"
        else -> "desconocido ($state)"
    }

    private fun audioTypeName(type: Int): String = when (type) {
        AudioDeviceInfo.TYPE_BLUETOOTH_A2DP -> "Bluetooth A2DP (multimedia)"
        AudioDeviceInfo.TYPE_BLUETOOTH_SCO -> "Bluetooth SCO (llamadas)"
        AudioDeviceInfo.TYPE_BUILTIN_SPEAKER -> "Altavoz del telefono"
        AudioDeviceInfo.TYPE_BUILTIN_EARPIECE -> "Auricular del telefono"
        AudioDeviceInfo.TYPE_WIRED_HEADPHONES -> "Auriculares con cable"
        AudioDeviceInfo.TYPE_WIRED_HEADSET -> "Manos libres con cable"
        AudioDeviceInfo.TYPE_USB_DEVICE -> "Dispositivo USB"
        AudioDeviceInfo.TYPE_USB_HEADSET -> "Auriculares USB"
        AudioDeviceInfo.TYPE_USB_ACCESSORY -> "Accesorio USB"
        AudioDeviceInfo.TYPE_HDMI -> "HDMI"
        AudioDeviceInfo.TYPE_TELEPHONY -> "Telefonia"
        AudioDeviceInfo.TYPE_HEARING_AID -> "Audifono"
        AudioDeviceInfo.TYPE_BLE_HEADSET -> "Bluetooth LE Audio (headset)"
        AudioDeviceInfo.TYPE_BLE_SPEAKER -> "Bluetooth LE Audio (altavoz)"
        AudioDeviceInfo.TYPE_BLE_BROADCAST -> "Bluetooth LE Audio (broadcast)"
        else -> "Tipo $type"
    }

    fun timestamp(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())

    fun toPlainText(findings: List<Finding>): String {
        val sb = StringBuilder()
        sb.append("AA DOCTOR - informe de diagnostico\n")
        sb.append(timestamp()).append("\n")
        sb.append("=".repeat(52)).append("\n\n")
        findings.forEach { finding ->
            sb.append("[").append(finding.level.name).append("] ")
                .append(finding.title).append("\n")
            finding.detail.lines().forEach { sb.append("    ").append(it).append("\n") }
            sb.append("\n")
        }
        return sb.toString()
    }
}
