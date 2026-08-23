# AA Doctor

App Android de **diagnostico** para tres problemas concretos en un Samsung Galaxy
S23+ conectado a un Hyundai Venue SEL 2023 (Android Auto inalambrico):

1. El icono de YouTube Music no aparece en el lanzador de Android Auto.
2. Las notas de voz de WhatsApp no salen por los parlantes del auto.
3. Cualquier otra anomalia de enrutamiento de audio que se pueda medir.

## Que hace y que NO hace

Esta app es de **solo lectura**. No modifica ningun ajuste del sistema, no declara
permiso de INTERNET y no envia datos a ninguna parte.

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
- Enumeracion en vivo de las salidas activas: distingue **A2DP** (multimedia) de
  **SCO** (llamadas). Ejecutado dentro del auto, esto prueba empiricamente si existe
  o no una ruta para el audio de WhatsApp.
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

## Permisos

Solo `BLUETOOTH_CONNECT`, para leer el estado de los perfiles y la lista de equipos
emparejados. La visibilidad de paquetes usa un bloque `<queries>` acotado a las apps
concretas que necesita inspeccionar — deliberadamente **no** usa `QUERY_ALL_PACKAGES`.

## Compilacion

El APK se compila en GitHub Actions (`.github/workflows/build-apk.yml`) y se publica
como release descargable. Para compilar en local hace falta el SDK de Android:

```
cd android-auto-doctor
./gradlew assembleDebug
```
