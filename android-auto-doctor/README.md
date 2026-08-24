# AA Doctor

App Android de **diagnostico** para tres problemas concretos en un Samsung Galaxy
S23+ conectado a un Hyundai Venue SEL 2023 (Android Auto inalambrico):

1. El icono de YouTube Music no aparece en el lanzador de Android Auto.
2. Las notas de voz de WhatsApp no salen por los parlantes del auto.
3. Cualquier otra anomalia de enrutamiento de audio que se pueda medir.

## Que hace y que NO hace

Esta app es de **solo lectura**. No modifica ningun ajuste del sistema y el diagnostico
se calcula entero en el dispositivo: nunca se transmite. Desde la v5 si declara permiso
de INTERNET, y lo usa exclusivamente el actualizador — ver **Permisos** mas abajo.

Eso no es una decision de diseno conservadora: es que Android **no permite** que una
app de terceros, en un telefono sin root, haga ninguna de estas cosas:

| Accion | Por que es imposible |
|---|---|
| Marcar el checkbox del lanzador de Android Auto | Es configuracion privada de otra app. No hay API publica. |
| Activar el perfil Bluetooth A2DP | `setConnectionPolicy()` exige `BLUETOOTH_PRIVILEGED` (firma de sistema). |
| Redirigir el audio *de WhatsApp* a otra salida | Ninguna API permite tocar el audio de otra app. Es una frontera de seguridad. |
| Sacar a YouTube Music de la suspension profunda | Solo se puede pedir exencion para uno mismo. |
| Borrar la cache de otra app | `DELETE_CACHE_FILES` es permiso de sistema. |
| Revertir la version de Android Auto | Requiere privilegios de sistema. |

Cualquier APK que prometa hacer esas cosas sin root, miente.

Lo que si puede hacer, y es el proposito de la app, es **medir el estado real** y
senalar cual de las causas posibles es la que aplica.

## Comprobaciones

**YouTube Music / Android Auto**
- Instalada, habilitada y visible desde el perfil actual (detecta Carpeta Segura).
- **Si registra `MediaBrowserService`** — la comprobacion decisiva: sin ese servicio
  Android Auto no puede mostrar la app *nunca*, y ningun ajuste lo cambia. Es lo que
  delata a las builds modificadas.
- Origen de instalacion (Play Store / Galaxy Store / sideload).
- Exencion de optimizacion de bateria (la suspension profunda de Samsung).
- Lista completa de apps de musica que Android Auto puede ver.
- Version de Android Auto, con aviso si cae en el rango 16.4 / 16.5 afectado por el
  bug de notas de voz.

**Ruta de audio**
- Enumeracion en vivo de las salidas activas: distingue las rutas multimedia
  (**A2DP** y **LE Audio**) de **SCO** (solo llamadas). Ejecutado dentro del auto, esto
  prueba empiricamente si existe o no una ruta para el audio de WhatsApp. Contar solo
  el A2DP daba un falso "sin Bluetooth" en los equipos que van por LE Audio.
- Estado de los perfiles Bluetooth y equipos emparejados.
- Volumen por canal (detecta el multimedia en cero).
- Modo de audio: `MODE_IN_COMMUNICATION` delata el enrutamiento al auricular por
  sensor de proximidad.

## Uso

Ejecuta el diagnostico **dos veces** y compara:
- una vez en casa,
- otra **dentro del auto, con Android Auto ya conectado**.

La segunda es la unica que sirve para el problema de WhatsApp. "Compartir informe"
exporta todo como texto plano.

## Actualizador integrado

`Updater.kt` consulta la API de releases de GitHub, compara la etiqueta del ultimo
(`aa-doctor-v<n>`) contra `BuildConfig.VERSION_CODE`, descarga el APK y se lo entrega al
instalador del sistema via `FileProvider`. CI mantiene ambos numeros sincronizados
pasando `-PappVersionCode=${{ github.run_number }}` y etiquetando con el mismo valor.

**No instala en silencio.** Android no lo permite sin root ni privilegios de propietario
de dispositivo: hay que autorizar la app como origen de instalacion y despues confirmar
en el dialogo del sistema. Lo que se elimina es buscar el enlace, abrir el navegador y
localizar el archivo descargado.

## Permisos

- `BLUETOOTH_CONNECT` — leer el estado de los perfiles y los equipos emparejados.
- `INTERNET` y `ACCESS_NETWORK_STATE` — **solo** el actualizador.
- `REQUEST_INSTALL_PACKAGES` — lanzar el instalador con el APK descargado.

Hasta la v4 la app no declaraba `INTERNET`, y por tanto no podia enviar nada a ninguna
parte ni queriendo. Esa garantia se pierde al anadir el actualizador, y conviene decirlo
claro. Lo que se mantiene: el diagnostico se calcula entero en el dispositivo y no se
transmite. `Updater.kt` es el unico archivo que abre una conexion, y solo habla con
`api.github.com` y con la URL de descarga del release.

La visibilidad de paquetes usa un bloque `<queries>` acotado a las apps concretas que
necesita inspeccionar — deliberadamente **no** usa `QUERY_ALL_PACKAGES`.

## Firma

`keystore/aadoctor.keystore` esta versionado y firma todos los builds, debug y release.

No es un descuido. Un runner de CI arranca sin `~/.android/debug.keystore`, asi que
Gradle genera uno aleatorio en cada ejecucion y cada release sale firmado con una clave
distinta. Android entonces rechaza instalar una version sobre la anterior con "No se
instalo la app", porque para el sistema son apps distintas reclamando el mismo
`applicationId`. Eso ocurrio entre las versiones v1, v2 y v3, cuyos certificados no
coinciden entre si.

La clave no protege nada: la app se instala a mano y nunca se publica en Play Store.
Que sea publica solo significa que cualquiera podria firmar un APK que Android aceptaria
como actualizacion de `com.jpd.aadoctor` — y aun asi habria que instalarlo manualmente.
**No reutilizar esta clave para ninguna app que si vaya a publicarse.**

## Compilacion

El APK se compila en GitHub Actions (`.github/workflows/build-apk.yml`) y se publica
como release descargable. Para compilar en local hace falta el SDK de Android:

```
cd android-auto-doctor
./gradlew assembleDebug
```
