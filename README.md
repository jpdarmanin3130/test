# Produccion vocal: afinacion, coro gospel, palmas y mezcla

Cadena de produccion completa, escrita desde cero en NumPy/SciPy, que toma una
nota de voz cruda y devuelve una mezcla estereo masterizada con la voz afinada,
un coro gospel a capella derivado de la propia voz, palmas a tiempo y reverb.

```bash
pip install numpy scipy soundfile          # ffmpeg tambien es necesario
python3 render.py entrada.opus out/voz_gospel.wav
python3 qc.py out/voz_gospel.wav entrada.wav
```

## Que hace, en orden

1. **Analisis** (`dsp/analysis.py`) — f0 con YIN (diferencia normalizada
   acumulada, interpolacion parabolica), reparacion de errores de octava contra
   la mediana movil, segmentacion en notas, deteccion de centro tonal y busqueda
   de rejilla ritmica sobre los ataques de nota.
2. **Limpieza** (`render.py`) — paso alto, resta espectral con perfil de ruido
   tomado del tramo mas silencioso, expansor suave.
3. **Afinacion** (`dsp/psola.py`) — TD-PSOLA. Cada nota se centra en su semitono
   conservando el vibrato rapido (85 %) y quitando la deriva lenta (85 %).
   Fuerza 0.90, correccion maxima 1.5 semitonos.
4. **Coro** (`dsp/choir.py`) — 16 voces repartidas en seis partes SATB,
   generadas transponiendo la voz solista ya afinada. Cada voz lleva su propio
   desplazamiento de formantes, detune, retardo, deriva de entonacion y paneo.
   Una automatizacion abre el coro en las notas tenidas y lo cierra en los
   adornos.
5. **Palmas** (`dsp/claps.py`) — palmas sintetizadas (resonancia de la cavidad
   de las manos + chasquido + golpe grave), agrupadas en multitud y colocadas en
   los tiempos 2 y 4 con humanizacion.
6. **Reverb** (`dsp/reverb.py`) — conviolucion con IRs sinteticas: reflexiones
   tempranas discretas mas cola difusa con RT60 distinto por banda. Placa corta
   para el solista, sala grande para coro y palmas.
7. **Mezcla y master** — EQ y dinamica por canal, envios de reverb, compresion
   de pegamento, saturacion y limitador con lookahead.

## Limite honesto de este repositorio

**El coro sintetico no funciona y no se ha logrado que funcione.** Todo lo que
hay aqui se verifico por medicion, y las medidas salen bien: la afinacion pasa
de 25.8 a 9.3 cents, los tonos del acorde estan donde deben con las notas
ajenas 21 dB por debajo, el pico real cae en -1.0 dBTP. Ninguna de esas metricas
dice si el resultado suena bien, y al escucharlo no suena bien.

Las razones son del enfoque, no del ajuste de parametros:

- Dieciocho voces derivadas de una sola voz son dieciocho copias de la misma
  persona cantando las mismas palabras en el mismo instante. Por mucho detune,
  vibrato, scoop y retardo que se les aplique, el oido lo lee como chorus, no
  como personas.
- Convertir voz masculina en femenina moviendo formantes +24 % tiene un techo
  bajo: suena a hombre acelerado. Es un limite conocido de la tecnica.
- La fuente es un audio de mensajeria ya procesado, mono y con techo en
  7.5 kHz. Apilar capas sinteticas encima multiplica los artefactos que ya trae.

Lo que si da resultados fiables es la parte que no inventa timbres: afinacion,
palmas y pisadas sintetizadas, reverb, mezcla y mastering. Para un coro de
verdad hacen falta voces reales grabadas.

## Decisiones de arreglo

**Armonizacion por acordes cuando hay tonalidad clara** (`dsp/harmony.py`).
Cada nota del solista recibe un acorde del tono que la contiene, elegido por el
papel de esa nota dentro del acorde, las notas comunes con el acorde anterior,
el reposo y la fatiga (un acorde muy usado pierde peso). Despues cada parte
recibe la nota del acorde mas cercana a su registro y a lo que acababa de
cantar, sin unisonos exactos entre partes.

**Intervalos perfectos cuando no la hay.** Si ninguna escala supera el 70 % de
cobertura de energia y las clases mas fuertes son vecinas cromaticas,
armonizar por terceras produce choques. En ese caso el coro se construye solo
con octavas, cuartas y quintas.

**Formantes por registro.** PSOLA conserva los formantes al transponer, lo que
haria que la soprano sonara como el mismo cuerpo cantando agudo. Cada parte
remuestrea el grano para mover el formante segun su registro (0.91 en el bajo,
1.11 en la soprano), asi el bloque suena a personas distintas.

**El coro solo canta vocales.** Las voces se multiplican por la mascara de
sonoridad del contorno de pitch, de modo que las consonantes del solista no se
duplican dieciseis veces.

## Detalles que costaron encontrar

- **El PSOLA debe avanzar con la distancia real entre marcas, no con el periodo
  nominal `sr/f0`.** Con el periodo nominal, las marcas de sintesis se
  descolocan respecto a las de analisis y la fase se destruye: con ratio 1 la
  salida tenia correlacion -0.07 con la entrada. Con la distancia real,
  correlacion 0.9987 y error -25.7 dB.
- **Las marcas de pitch se encadenan por correlacion cruzada.** Elegir el pico
  de energia de cada periodo por separado hace que la marca salte entre picos
  vecinos: la afinacion "corregia" el centro de la nota pero *aumentaba* la
  inestabilidad dentro de ella (54 c -> 91 c). Con la busqueda encadenada baja
  a 34 c.
- **Compensacion de ganancia del PSOLA.** El solape Hann sobre dos periodos
  cumple COLA y suma 1, pero al cambiar el paso de sintesis y el largo del
  grano el solape pasa a `ratio/formante`. Sin compensar, una octava abajo
  llegaba 6 dB alta.

## Medidas verificadas

| | original | resultado |
|---|---|---|
| desviacion al semitono (media) | 25.4 cents | 9.3 cents |
| inestabilidad dentro de la nota | 54 cents | 34 cents |
| pico real | — | -1.4 dBTP |
| sonoridad | — | -11.8 LUFS (aprox) |
| correlacion L/R | mono | 0.63 (compatible en mono) |
| factor de cresta | — | 14.6 dB |
| palmas en la rejilla | — | 11/11 |

## Limite de la fuente

El original es un audio de mensajeria: mono, 16 kHz, Opus a ~19 kbps y con el
pico ya en 1.004 (recortado en la grabacion). No hay informacion por encima de
8 kHz, asi que el brillo se genera con un exciter armonico y no se puede
recuperar detalle real. Partiendo de una toma a 44.1/48 kHz sin comprimir el
resultado seria notablemente mejor.

## Estructura

```
render.py          pipeline completo -> premezcla con margen + stems
master.py          cadena de mastering y entrega multiformato
qc.py              control de calidad medido sobre la salida
dsp/core.py        filtros, dinamica, saturacion, utilidades
dsp/analysis.py    YIN, notas, tonalidad, onsets, rejilla ritmica
dsp/psola.py       marcas de pitch, afinacion y transposicion
dsp/formant.py     formantes independientes del tono, aire de respiracion
dsp/harmony.py     acordes diatonicos y conduccion de voces
dsp/choir.py       reparto SATB mixto, vibrato, scoop, automatizacion
dsp/claps.py       palmas, pisadas y patron gospel
dsp/reverb.py      IRs sinteticas y conviolucion
dsp/loudness.py    medicion ITU-R BS.1770-4 (LUFS, LRA, dBTP)
dsp/mastering.py   multibanda, ancho por bandas, limitador de pico real
```

## Medicion de sonoridad

`dsp/loudness.py` implementa BS.1770-4 de verdad: filtro K, bloques de 400 ms
con 75 % de solape, puerta absoluta a -70 LUFS y relativa a -10 LU, mas LRA y
pico real sobremuestreado. Calibrado contra las referencias del estandar: un
tono de 1 kHz a -20 dBFS en estereo mide -19.99 LUFS, el mismo tono solo en el
canal izquierdo mide -23.00 LUFS.
