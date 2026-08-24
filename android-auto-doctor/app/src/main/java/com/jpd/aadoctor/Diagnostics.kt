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

/** Pantalla de ajustes a la que lleva el boton de un hallazgo. */
enum class FixAction {
    NONE,
    OPEN_YTM_DETAILS,
    OPEN_YTM_STORE,
    OPEN_AA_DETAILS,
    OPEN_AA_APP,
    OPEN_WA_DETAILS,
    OPEN_BLUETOOTH,
    OPEN_SOUND_SETTINGS,
    OPEN_BATTERY_OPTIMIZATION
}

data class Finding(
    val title: String,
    val detail: String,
    val level: Level,
    /** Pasos concretos, en orden, para dejarlo arreglado. */
    val fix: String? = null,
    val action: FixAction = FixAction.NONE,
    val actionLabel: String? = null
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
                Level.PROBLEM,
                fix = "1. Abre Carpeta Segura y comprueba si YouTube Music esta ahi dentro.\n" +
                    "2. Si esta, desinstalala de Carpeta Segura.\n" +
                    "3. Instalala desde Play Store en el perfil normal.\n" +
                    "4. Abrela una vez e inicia sesion.\n" +
                    "5. Reconecta el auto y vuelve a ejecutar este diagnostico.",
                action = FixAction.OPEN_YTM_STORE,
                actionLabel = "Abrir YouTube Music en Play Store"
            )
            return f
        }

        f += Finding("YouTube Music instalada", "Version ${info.versionName ?: "desconocida"}", Level.OK)

        val appInfo = info.applicationInfo
        val disabled = appInfo != null && !appInfo.enabled
        val installer = installerOf(ctx, PKG_YTM)
        val fromOfficialStore =
            installer == "com.android.vending" || installer == "com.sec.android.app.samsungapps"
        val preinstalled = appInfo != null &&
            (appInfo.flags and android.content.pm.ApplicationInfo.FLAG_SYSTEM) != 0

        if (disabled) {
            f += Finding(
                "CAUSA ENCONTRADA: YouTube Music esta DESACTIVADA",
                "La app esta deshabilitada a nivel de sistema.\n\n" +
                    "Esto lo explica todo de golpe: una app desactivada no publica sus " +
                    "componentes, asi que Android Auto no puede verla y tampoco aparece en " +
                    "'Personalizar el lanzador de aplicaciones'. Ningun ajuste del auto lo " +
                    "arregla mientras siga asi." +
                    if (preinstalled) {
                        "\n\nViene preinstalada en el telefono, por eso se pudo desactivar pero " +
                            "no desinstalar."
                    } else "",
                Level.PROBLEM,
                fix = "Las apps desactivadas suelen estar ocultas en el listado normal de " +
                    "Ajustes, asi que la via mas fiable es Play Store:\n\n" +
                    "1. Abre Play Store y busca YouTube Music. En su ficha vera un boton " +
                    "'Activar' en lugar de 'Abrir'. Pulsalo.\n" +
                    "   Alternativa: Ajustes -> Aplicaciones -> filtro de arriba -> " +
                    "'Desactivadas' -> YouTube Music -> Activar.\n" +
                    "2. Abrela una vez e inicia sesion.\n" +
                    "3. Ponla en Bateria -> Sin restricciones (mira el aviso de mas abajo).\n" +
                    "4. Reconecta el auto y vuelve a ejecutar el diagnostico.",
                action = FixAction.OPEN_YTM_STORE,
                actionLabel = "Abrir YouTube Music en Play Store"
            )
        }

        // ---- La comprobacion decisiva ----
        val browsers = mediaBrowserPackages(ctx)
        if (browsers.contains(PKG_YTM)) {
            f += Finding(
                "Servicio de medios: REGISTRADO",
                "YouTube Music expone correctamente MediaBrowserService.\n\n" +
                    "Esto significa que Android Auto SI es capaz de verla. Por lo tanto el icono " +
                    "ausente no es culpa de la app: es configuracion.",
                Level.OK,
                fix = "Aplica estos pasos en orden y reconecta el auto despues de cada uno:\n\n" +
                    "1. Ajustes de Android Auto -> 'Personalizar el lanzador de aplicaciones'. " +
                    "Marca YouTube Music y arrastrala arriba del todo.\n" +
                    "2. Si ya estaba marcada: borra los datos de Android Auto. Ficha de Android " +
                    "Auto -> Almacenamiento -> Borrar datos. Esto fuerza un reescaneo completo de " +
                    "las apps de medios y arregla una lista de lanzador corrupta o desactualizada. " +
                    "Tendras que volver a aceptar los permisos la primera vez que conectes.\n" +
                    "3. Revisa el aviso de bateria de mas abajo si aparece.",
                action = FixAction.OPEN_AA_DETAILS,
                actionLabel = "Abrir ficha de Android Auto"
            )
        } else if (disabled) {
            // Una app desactivada no publica sus componentes, asi que la ausencia del
            // servicio no dice nada sobre la app en si. Acusar aqui a una build
            // modificada seria un diagnostico falso.
            f += Finding(
                "Servicio de medios: no evaluable",
                "YouTube Music no registra '$MEDIA_BROWSER_ACTION', pero eso es consecuencia " +
                    "de estar desactivada, no una causa aparte: una app deshabilitada no " +
                    "publica ninguno de sus componentes.\n\n" +
                    "Actívala primero y vuelve a ejecutar el diagnostico. Si entonces el " +
                    "servicio sigue sin aparecer, ahi si habra algo mal en la instalacion.",
                Level.INFO
            )
        } else if (fromOfficialStore) {
            // Servicio ausente, app activa y origen legitimo: no es una build modificada.
            f += Finding(
                "CAUSA ENCONTRADA: sin MediaBrowserService",
                "YouTube Music esta activa y viene de una tienda oficial, pero NO registra el " +
                    "servicio '$MEDIA_BROWSER_ACTION'.\n\n" +
                    "Sin ese servicio Android Auto no puede mostrarla, hagas lo que hagas en los " +
                    "ajustes. Con un origen legitimo esto apunta a una instalacion corrupta o a " +
                    "una actualizacion a medias, no a una build modificada.",
                Level.PROBLEM,
                fix = "1. Ficha de YouTube Music -> Almacenamiento -> Borrar cache.\n" +
                    "2. Si sigue igual: desinstala las actualizaciones (menu de los tres puntos " +
                    "en la ficha) y deja que Play Store la actualice de nuevo.\n" +
                    "3. Abrela e inicia sesion.\n" +
                    "4. Vuelve a ejecutar el diagnostico: esta tarjeta debe pasar a REGISTRADO.",
                action = FixAction.OPEN_YTM_DETAILS,
                actionLabel = "Abrir ficha de YouTube Music"
            )
        } else {
            f += Finding(
                "CAUSA ENCONTRADA: sin MediaBrowserService",
                "YouTube Music esta instalada pero NO registra el servicio " +
                    "'$MEDIA_BROWSER_ACTION', y no fue instalada desde una tienda oficial.\n\n" +
                    "Sin ese servicio Android Auto no puede mostrarla NUNCA, hagas lo que hagas " +
                    "en los ajustes. Ningun checkbox lo arregla.\n\n" +
                    "Es lo que ocurre con builds modificadas (ReVanced, 'Premium' de terceros).",
                Level.PROBLEM,
                fix = "1. Desinstala la version actual de YouTube Music.\n" +
                    "2. Instala la oficial desde Play Store (boton de abajo).\n" +
                    "3. Abrela e inicia sesion.\n" +
                    "4. Reconecta el auto y vuelve a ejecutar el diagnostico: esta tarjeta debe " +
                    "pasar a REGISTRADO.",
                action = FixAction.OPEN_YTM_STORE,
                actionLabel = "Abrir YouTube Music en Play Store"
            )
        }

        // ---- Origen de instalacion ----
        f += when (installer) {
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
                    "Origen de instalacion: $installer",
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
                    "la suspension profunda mata su servicio de medios y Android Auto deja de verla.",
                Level.WARN,
                fix = "1. Pulsa el boton de abajo para abrir la ficha de YouTube Music.\n" +
                    "2. Entra en 'Bateria' y elige 'Sin restricciones'.\n" +
                    "3. Vuelve a Ajustes -> Bateria -> Limites de uso en segundo plano.\n" +
                    "4. Saca YouTube Music de 'Apps en suspension' y de 'Apps en suspension profunda'.\n" +
                    "5. Desactiva 'Poner en suspension apps no utilizadas'.\n" +
                    "6. Vuelve aqui y ejecuta el diagnostico otra vez: esta tarjeta debe ponerse verde.",
                action = FixAction.OPEN_YTM_DETAILS,
                actionLabel = "Abrir ficha de YouTube Music"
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

        f += if (isBatteryExempt(ctx, PKG_AA)) {
            Finding(
                "Optimizacion de bateria (Android Auto)",
                "Android Auto esta exenta (Sin restricciones). Correcto.",
                Level.OK
            )
        } else {
            Finding(
                "Android Auto con optimizacion de bateria activa",
                "Android Auto NO esta exenta de la optimizacion de bateria.\n\n" +
                    "En el modo inalambrico la sesion vive en un servicio en segundo plano del " +
                    "telefono: si la suspension profunda lo mata, la conexion con el auto se cae " +
                    "o directamente no se establece.",
                Level.WARN,
                fix = "1. Pulsa el boton de abajo para abrir la ficha de Android Auto.\n" +
                    "2. Entra en 'Bateria' y elige 'Sin restricciones'.\n" +
                    "3. Comprueba tambien que no este en 'Apps en suspension profunda' " +
                    "(Ajustes -> Bateria -> Limites de uso en segundo plano).",
                action = FixAction.OPEN_AA_DETAILS,
                actionLabel = "Abrir ficha de Android Auto"
            )
        }

        val parts = v.split(".")
        val major = parts.getOrNull(0)?.toIntOrNull()
        val minor = parts.getOrNull(1)?.toIntOrNull()
        if (major == 16 && (minor == 4 || minor == 5)) {
            f += Finding(
                "Version afectada por el bug de notas de voz",
                "Android Auto $v cae en el rango 16.4 / 16.5, que rompio la reproduccion de notas " +
                    "de voz de WhatsApp: la barra de progreso avanza y no sale audio por ningun lado.\n\n" +
                    "Es un fallo de Google, no de tu configuracion: no hay nada mal en tu " +
                    "telefono ni en el auto.\n\n" +
                    "Se arregla actualizando, o volviendo atras si la actualizacion todavia no " +
                    "trae la correccion. Los pasos exactos estan aqui debajo.",
                Level.PROBLEM,
                fix = "1. Actualiza Android Auto en Play Store y vuelve a probar.\n" +
                    "2. Si sigue igual: abre la ficha de Android Auto (boton de abajo), menu de los " +
                    "tres puntos -> 'Desinstalar actualizaciones'.\n" +
                    "3. Conecta el auto y comprueba si ya suenan las notas de voz.\n" +
                    "4. Deja que se actualice de nuevo cuando Google publique la correccion.",
                action = FixAction.OPEN_AA_DETAILS,
                actionLabel = "Abrir ficha de Android Auto"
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
        // LE Audio (Bluetooth 5.2) tambien es una ruta multimedia, y en los Galaxy
        // recientes puede sustituir por completo al A2DP. Mirar solo el A2DP hacia que
        // una salida multimedia perfectamente valida se contase como "sin Bluetooth",
        // que es justo la pregunta que esta app existe para responder.
        val hasLeAudio = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && devices.any {
            it.type == AudioDeviceInfo.TYPE_BLE_HEADSET ||
                it.type == AudioDeviceInfo.TYPE_BLE_SPEAKER ||
                (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                    it.type == AudioDeviceInfo.TYPE_BLE_BROADCAST)
        }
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

            hasLeAudio -> f += Finding(
                "Ruta multimedia al auto: DISPONIBLE (LE Audio)",
                "Hay una salida Bluetooth LE Audio activa. No es A2DP, pero es igualmente una " +
                    "ruta multimedia: el audio de WhatsApp SI tiene por donde salir.\n\n" +
                    "Si aun asi no se escucha, la causa esta mas abajo: revisa el volumen " +
                    "multimedia y el modo de audio.",
                Level.OK
            )

            hasSco -> f += Finding(
                "CAUSA ENCONTRADA: solo ruta de llamada (SCO), sin ruta multimedia",
                "Hay Bluetooth conectado, pero UNICAMENTE con el perfil de llamadas. Ni A2DP ni " +
                    "LE Audio estan activos, asi que no hay ningun perfil multimedia.\n\n" +
                    "Es exactamente lo que ocurre con Android Auto inalambrico: la sesion se muda a " +
                    "Wi-Fi y libera el A2DP. Y como WhatsApp no es una app de medios de Android Auto, " +
                    "su audio no tiene ninguna ruta hacia los parlantes.\n\n" +
                    "No hay ajuste que arregle esto: la ruta no existe.",
                Level.PROBLEM,
                fix = "Esto NO se arregla con ajustes. Elige una de las dos vias:\n\n" +
                    "A) Recomendada, conservando Android Auto: no le des play en WhatsApp. Toca la " +
                    "notificacion del mensaje en la pantalla del auto, o di 'Hey Google, reproduce " +
                    "mis mensajes'. Esa ruta usa el canal de audio de Android Auto y si suena.\n\n" +
                    "B) Si insistes en darle play desde la app: desconecta Android Auto y pon la " +
                    "fuente del auto en 'Bluetooth Audio'. Ahi el A2DP vuelve y sale todo el audio " +
                    "del telefono. Pierdes la interfaz de Android Auto.\n\n" +
                    "Prueba barata antes de rendirte: conecta el cable USB y mira si el auto te deja " +
                    "elegir 'Bluetooth Audio' como fuente con el cable puesto. En algunas centrales " +
                    "el A2DP sobrevive en modo cableado.",
                action = FixAction.OPEN_BLUETOOTH,
                actionLabel = "Abrir ajustes de Bluetooth"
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
                    "puedes tener el volumen del auto alto y el multimedia del telefono en cero.",
                Level.PROBLEM,
                fix = "1. Pon una nota de voz a reproducir.\n" +
                    "2. Mientras suena, pulsa el boton de subir volumen del telefono.\n" +
                    "3. Comprueba que el indicador diga 'Multimedia' y subelo hasta el maximo.\n" +
                    "4. Repitelo estando conectado al auto: Android guarda un volumen distinto por " +
                    "cada dispositivo de salida."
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
                    "Por eso no sale por el auto.",
                Level.PROBLEM,
                fix = "1. Saca el telefono del bolsillo y no lo dejes boca abajo.\n" +
                    "2. Comprueba que el soporte del auto no tape la parte superior de la pantalla, " +
                    "donde esta el sensor de proximidad.\n" +
                    "3. Vuelve a darle play a la nota de voz sin acercar la mano a esa zona.\n" +
                    "4. Ejecuta el diagnostico otra vez: el modo debe decir NORMAL."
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

        if (Build.MANUFACTURER.equals("samsung", ignoreCase = true)) {
            f += Finding(
                "Samsung: revisa 'Sonido de aplicacion independiente'",
                "Esta funcion de One UI reenvia el audio de una app concreta a otra salida, y esta " +
                    "documentada como incompatible con Android Auto en la serie Galaxy S23: " +
                    "produce exactamente el sintoma de que una app suene por el telefono en vez de " +
                    "por el auto.\n\n" +
                    "El sistema no deja leer su estado desde otra app, asi que tienes que mirarlo tu.",
                Level.WARN,
                fix = "1. Pulsa el boton de abajo (Ajustes de sonido).\n" +
                    "2. Entra en 'Sonido de aplicacion independiente'.\n" +
                    "3. Si esta activado, desactivalo.\n" +
                    "4. Reinicia el telefono y vuelve a probar en el auto.",
                action = FixAction.OPEN_SOUND_SETTINGS,
                actionLabel = "Abrir ajustes de sonido"
            )
        }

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
            // En los Galaxy recientes el audio multimedia puede ir por LE Audio en vez de
            // A2DP. Sin esta linea la tarjeta decia "A2DP: DESCONECTADO" y daba a entender
            // que no habia ruta multimedia cuando si la habia.
            val leAudio = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                adapter.getProfileConnectionState(BluetoothProfile.LE_AUDIO)
            } else {
                null
            }
            val bonded = adapter.bondedDevices
            val bondedText = if (bonded.isEmpty()) {
                "(ninguno)"
            } else {
                bonded.joinToString("\n") { "- ${it.name ?: it.address}" }
            }

            Finding(
                "Perfiles Bluetooth",
                "A2DP (audio multimedia): ${profileStateName(a2dp)}\n" +
                    (leAudio?.let { "LE Audio (multimedia): ${profileStateName(it)}\n" } ?: "") +
                    "HEADSET/HFP (llamadas): ${profileStateName(headset)}\n\n" +
                    "Equipos emparejados:\n$bondedText",
                if (a2dp == BluetoothProfile.STATE_CONNECTED ||
                    leAudio == BluetoothProfile.STATE_CONNECTED
                ) Level.OK else Level.INFO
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
        val pkg = whatsappPackage(ctx)

        if (pkg == null) {
            f += Finding("WhatsApp: no detectada", "No encuentro WhatsApp en este perfil.", Level.WARN)
            return f
        }

        val info = try { pm.getPackageInfo(pkg, 0) } catch (_: Exception) { null }
        f += Finding("WhatsApp instalada", "Version ${info?.versionName ?: "desconocida"}  ($pkg)", Level.INFO)

        f += if (isBatteryExempt(ctx, pkg)) {
            Finding(
                "Optimizacion de bateria (WhatsApp)",
                "WhatsApp esta exenta (Sin restricciones). Correcto.",
                Level.OK
            )
        } else {
            Finding(
                "WhatsApp con optimizacion de bateria activa",
                "WhatsApp NO esta exenta de la optimizacion de bateria.\n\n" +
                    "La ruta que funciona en el auto — tocar la notificacion o pedirle al " +
                    "asistente que lea los mensajes — depende de que las notificaciones lleguen " +
                    "al momento. Con suspension profunda llegan tarde o no llegan mientras " +
                    "conduces.",
                Level.WARN,
                fix = "1. Pulsa el boton de abajo para abrir la ficha de WhatsApp.\n" +
                    "2. Entra en 'Bateria' y elige 'Sin restricciones'.\n" +
                    "3. Sacala de 'Apps en suspension profunda' si esta ahi " +
                    "(Ajustes -> Bateria -> Limites de uso en segundo plano).",
                action = FixAction.OPEN_WA_DETAILS,
                actionLabel = "Abrir ficha de WhatsApp"
            )
        }

        f += Finding(
            "Por que WhatsApp no suena por el auto",
            "WhatsApp no es una app de medios de Android Auto: no aparece en el lanzador del auto " +
                "y su audio NO viaja por el canal de Android Auto.\n\n" +
                "Para que una nota de voz salga por los parlantes tiene que ir por Bluetooth A2DP. " +
                "Mira arriba si A2DP esta disponible: ese dato, medido dentro del auto, decide si el " +
                "problema tiene arreglo o no.\n\n" +
                "Ruta que siempre funciona: no le des play en la app. Toca la notificacion en la " +
                "pantalla del auto, o di 'Hey Google, reproduce mis mensajes'.",
            Level.INFO,
            fix = "Para que Android Auto pueda leerte los mensajes, WhatsApp tiene que estar " +
                "habilitado en sus notificaciones:\n\n" +
                "1. Abre los ajustes de Android Auto.\n" +
                "2. Entra en la seccion de notificaciones / 'Mostrar mensajes entrantes'.\n" +
                "3. Comprueba que WhatsApp este activado.",
            action = FixAction.OPEN_AA_APP,
            actionLabel = "Abrir Android Auto"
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

    /** El WhatsApp instalado en este perfil: el normal, el Business, o ninguno. */
    fun whatsappPackage(ctx: Context): String? =
        listOf(PKG_WA, PKG_WAB).firstOrNull { isInstalled(ctx.packageManager, it) }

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
        sb.append("AA DOCTOR ").append(BuildConfig.VERSION_NAME)
            .append(" - informe de diagnostico\n")
        sb.append(timestamp()).append("\n")
        sb.append("=".repeat(52)).append("\n\n")
        findings.forEach { finding ->
            sb.append("[").append(finding.level.name).append("] ")
                .append(finding.title).append("\n")
            finding.detail.lines().forEach { sb.append("    ").append(it).append("\n") }
            finding.fix?.let { fix ->
                sb.append("    COMO ARREGLARLO:\n")
                fix.lines().forEach { sb.append("      ").append(it).append("\n") }
            }
            sb.append("\n")
        }
        return sb.toString()
    }
}
