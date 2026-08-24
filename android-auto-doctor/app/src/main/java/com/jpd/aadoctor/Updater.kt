package com.jpd.aadoctor

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Actualizador integrado.
 *
 * Consulta el ultimo release publicado en GitHub, descarga el APK y se lo entrega al
 * instalador del sistema.
 *
 * Lo que NO hace, porque Android no lo permite sin root ni privilegios de propietario
 * de dispositivo: instalar en silencio. El sistema siempre muestra su dialogo de
 * confirmacion y el ultimo toque lo da la persona. Lo que se elimina es todo lo demas:
 * buscar el enlace, abrir el navegador y localizar el archivo descargado.
 *
 * Es el unico archivo del proyecto que abre una conexion de red. El diagnostico se
 * calcula entero en el telefono y nunca sale de el.
 */
object Updater {

    private const val LATEST_RELEASE_API =
        "https://api.github.com/repos/jpdarmanin3130/test/releases/latest"

    private const val TAG_PREFIX = "aa-doctor-v"

    data class Release(
        val versionCode: Int,
        val tag: String,
        val apkUrl: String,
        val sizeBytes: Long,
        /** Cuerpo completo de las notas del release, en markdown. */
        val notes: String
    )

    sealed class Check {
        data class UpToDate(val current: Int) : Check()
        data class Available(val release: Release, val current: Int) : Check()
        data class Failed(val reason: String) : Check()
    }

    /** Bloqueante: llamar siempre fuera del hilo principal. */
    fun check(currentVersionCode: Int): Check {
        val release = try {
            fetchLatest()
        } catch (e: Exception) {
            return Check.Failed(e.message ?: e.javaClass.simpleName)
        } ?: return Check.Failed("El release no trae ningun APK adjunto")

        return if (release.versionCode > currentVersionCode) {
            Check.Available(release, currentVersionCode)
        } else {
            Check.UpToDate(currentVersionCode)
        }
    }

    private fun fetchLatest(): Release? {
        val conn = (URL(LATEST_RELEASE_API).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 15_000
            readTimeout = 15_000
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("User-Agent", "AA-Doctor")
        }
        try {
            if (conn.responseCode != HttpURLConnection.HTTP_OK) {
                throw IllegalStateException("GitHub respondio ${conn.responseCode}")
            }
            val json = JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
            val tag = json.optString("tag_name")
            val version = tag.substringAfter(TAG_PREFIX, "").toIntOrNull()
                ?: throw IllegalStateException("Etiqueta inesperada: '$tag'")

            val assets = json.optJSONArray("assets") ?: return null
            for (i in 0 until assets.length()) {
                val asset = assets.optJSONObject(i) ?: continue
                val name = asset.optString("name")
                if (name.endsWith(".apk", ignoreCase = true)) {
                    return Release(
                        versionCode = version,
                        tag = tag,
                        apkUrl = asset.optString("browser_download_url"),
                        sizeBytes = asset.optLong("size"),
                        notes = json.optString("body")
                    )
                }
            }
            return null
        } finally {
            conn.disconnect()
        }
    }

    /**
     * Bloqueante. Descarga el APK a almacenamiento privado de la app y devuelve el
     * archivo. [onProgress] recibe 0..100, o -1 si el servidor no declara tamano.
     */
    fun download(ctx: Context, release: Release, onProgress: (Int) -> Unit): File {
        val dir = File(ctx.getExternalFilesDir(null), "updates").apply { mkdirs() }
        // Un archivo por version: evita instalar un APK viejo si una descarga se corta.
        dir.listFiles()?.forEach { it.delete() }
        val target = File(dir, "aa-doctor-${release.versionCode}.apk")
        val partial = File(dir, target.name + ".part")

        val conn = (URL(release.apkUrl).openConnection() as HttpURLConnection).apply {
            connectTimeout = 20_000
            readTimeout = 60_000
            instanceFollowRedirects = true
            setRequestProperty("User-Agent", "AA-Doctor")
        }
        try {
            if (conn.responseCode != HttpURLConnection.HTTP_OK) {
                throw IllegalStateException("La descarga respondio ${conn.responseCode}")
            }
            val total = if (release.sizeBytes > 0) release.sizeBytes else conn.contentLength.toLong()
            var read = 0L
            var lastPct = -1

            conn.inputStream.use { input ->
                partial.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val n = input.read(buffer)
                        if (n < 0) break
                        output.write(buffer, 0, n)
                        read += n
                        if (total > 0) {
                            val pct = ((read * 100) / total).toInt().coerceIn(0, 100)
                            if (pct != lastPct) {
                                lastPct = pct
                                onProgress(pct)
                            }
                        } else {
                            onProgress(-1)
                        }
                    }
                }
            }

            if (total > 0 && read != total) {
                throw IllegalStateException("Descarga incompleta: $read de $total bytes")
            }
            if (!partial.renameTo(target)) {
                throw IllegalStateException("No se pudo finalizar el archivo descargado")
            }
            return target
        } catch (e: Exception) {
            partial.delete()
            throw e
        } finally {
            conn.disconnect()
        }
    }

    /** Intent que abre el instalador del sistema con el APK descargado. */
    fun installIntent(ctx: Context, apk: File): Intent {
        val uri: Uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.updates", apk)
        return Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    /**
     * Extrae la seccion "Novedades" de las notas del release, para ensenarla antes de
     * descargar. Devuelve null si el release no la trae (versiones viejas del workflow).
     */
    fun changeSummary(notes: String): String? {
        val lines = notes.lines()
        val start = lines.indexOfFirst { it.trim().startsWith("## Novedades") }
        if (start < 0) return null
        val out = StringBuilder()
        for (i in start + 1 until lines.size) {
            val line = lines[i]
            if (line.trim().startsWith("## ")) break
            out.appendLine(line)
        }
        val text = out.toString().trim()
        if (text.isBlank()) return null
        return if (text.length > 500) text.take(500).trimEnd() + "..." else text
    }

    fun humanSize(bytes: Long): String =
        if (bytes <= 0) "tamano desconocido"
        else String.format(java.util.Locale.US, "%.1f MB", bytes / 1_048_576.0)
}
