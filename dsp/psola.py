"""TD-PSOLA: marcas de pitch, afinacion y transposicion con formantes."""
import numpy as np
from . import core, analysis as A


# ------------------------------------------------------- contorno continuo
def continuous_pitch(tr, n, sr, default_hz=150.0):
    """Interpola el contorno a nivel de muestra y devuelve (midi, voz)."""
    t, m = tr['t'], tr['midi']
    ok = ~np.isnan(m)
    idx = np.arange(n) / sr
    if ok.sum() < 2:
        return np.full(n, A.hz2midi(default_hz)), np.zeros(n, bool)
    midi = np.interp(idx, t[ok], m[ok], left=m[ok][0], right=m[ok][-1])
    voiced = np.interp(idx, t, ok.astype(float), left=0, right=0) > 0.5
    return midi, voiced


def pitch_marks(x, sr, midi, voiced, uv_period_ms=7.0, search=0.28):
    """Marcas de pitch periodo a periodo, encadenadas por correlacion cruzada.

    Elegir el pico de energia de cada periodo por separado hace que la marca
    salte entre picos vecinos y el PSOLA suene aspero. Aqui cada marca se
    busca correlacionando el periodo anterior con la zona candidata, asi la
    cadena mantiene la misma fase de la onda a lo largo de toda la nota.
    """
    n = len(x)
    lp = core.lowpass(x, 1100.0, sr, order=2)

    def period_at(i):
        i = min(max(i, 0), n - 1)
        if voiced[i]:
            return float(np.clip(sr / A.midi2hz(midi[i]), sr / 520.0, sr / 65.0))
        return sr * uv_period_ms / 1000.0

    marks = []
    i = 0
    while i < n and not voiced[i]:
        marks.append(i)
        i += int(period_at(i))
    if i >= n:
        return np.array(marks, dtype=int)
    # primera marca sonora: pico de energia dentro del primer periodo
    T = int(period_at(i))
    a, b = i, min(n, i + T)
    marks.append(a + int(np.argmax(np.abs(lp[a:b]))) if b > a else i)

    while True:
        prev = marks[-1]
        T = int(round(period_at(prev)))
        if not voiced[min(prev, n - 1)]:
            nxt = prev + T
            if nxt >= n:
                break
            marks.append(nxt)
            continue
        w = max(2, int(T * search))
        h = T // 2
        c = prev + T
        lo, hi = c - w - h, c + w + h + 1
        if hi >= n or prev - h < 0:
            if prev + T >= n:
                break
            marks.append(prev + T)
            continue
        tpl = lp[prev - h:prev + h + 1]
        reg = lp[lo:hi]
        num = np.correlate(reg, tpl, 'valid')
        cs = np.cumsum(np.concatenate(([0.0], reg.astype(np.float64) ** 2)))
        L = len(tpl)
        den = np.sqrt(np.maximum(cs[L:L + len(num)] - cs[0:len(num)], 1e-12) * float(tpl @ tpl) + 1e-12)
        score = num / den
        # sesgo suave hacia el periodo nominal: evita derivas de medio periodo
        off = np.arange(len(score)) - w
        score = score * np.exp(-0.5 * (off / (w * 0.9)) ** 2)
        nxt = c + int(np.argmax(score)) - w
        nxt = max(prev + max(4, int(T * 0.55)), min(nxt, prev + int(T * 1.6)))
        if nxt >= n:
            break
        marks.append(nxt)
    return np.array(marks, dtype=int)


def _periods(marks, sr, midi=None, voiced=None, uv_period_ms=7.0):
    """Periodo local = distancia real entre marcas consecutivas.

    Usar el periodo nominal (sr/f0) en vez del espaciado real descoloca las
    marcas de sintesis respecto a las de analisis y destruye la fase: con
    ratio 1 la salida deja de parecerse a la entrada. Con la distancia real,
    ratio 1 reconstruye la senal muestra a muestra.
    """
    if len(marks) < 2:
        return np.full(max(len(marks), 1), sr * uv_period_ms / 1000.0)
    d = np.diff(marks).astype(float)
    T = np.concatenate([d, d[-1:]])
    return np.clip(T, sr / 900.0, sr / 45.0)


def _resample(g, factor):
    """Remuestrea un grano por 'factor' conservando el centro (mueve formantes)."""
    if abs(factor - 1.0) < 1e-4:
        return g
    n = len(g)
    m = max(4, int(round(n / factor)))
    src = np.linspace(0, n - 1, m)
    return np.interp(src, np.arange(n), g)


def psola(x, sr, marks, T, ratio, formant=1.0, jitter_cents=0.0, seed=0):
    """Sintesis PSOLA. ratio[] por muestra: f_destino / f_origen."""
    rng = np.random.default_rng(seed)
    y = np.zeros(len(x) + sr // 2)
    n = len(x)
    if len(marks) < 3:
        return y[:n]
    s = float(marks[0])
    k = 0
    guard = 0
    while s < n and guard < 4_000_000:
        guard += 1
        # marca de analisis mas cercana en el tiempo
        while k + 1 < len(marks) and abs(marks[k + 1] - s) <= abs(marks[k] - s):
            k += 1
        while k > 0 and abs(marks[k - 1] - s) < abs(marks[k] - s):
            k -= 1
        a, Ta = marks[k], T[k]
        r = int(round(Ta))
        lo, hi = max(0, a - r), min(n, a + r + 1)
        g = x[lo:hi]
        if len(g) < 8:
            s += max(8.0, Ta)
            continue
        rr = float(ratio[min(int(s), n - 1)])
        if jitter_cents:
            rr *= 2.0 ** (rng.normal(0.0, jitter_cents) / 1200.0)
        rr = float(np.clip(rr, 0.25, 4.0))
        if formant != 1.0:
            g = _resample(g, formant)
        # El solape Hann sobre 2 periodos cumple COLA y suma 1. Al cambiar el
        # paso de sintesis (Ta/rr) y el largo del grano (2Ta/formant) el
        # solape pasa a rr/formant, asi que compensamos con su inverso.
        g = g * np.hanning(len(g)) * (formant / rr)
        core.add_at(y, g, int(round(s)) - (len(g) // 2))
        s += max(4.0, Ta / rr)
    return y[:n]


# ------------------------------------------------------------- afinacion
def _smooth(a, sr, ms):
    w = max(3, int(sr * ms / 1000.0))
    if w % 2 == 0:
        w += 1
    k = np.hanning(w)
    k /= k.sum()
    return np.convolve(a, k, mode='same')


def tuning_target(tr, notes, n, sr, strength=0.85, vibrato_keep=0.85,
                  drift_keep=0.15, max_corr=1.5, scale=None, root=0):
    """Curva de pitch destino: centra cada nota y conserva vibrato/portamento."""
    midi, voiced = continuous_pitch(tr, n, sr)
    smooth = _smooth(midi, sr, 130.0)
    vib = midi - smooth
    center = np.copy(smooth)

    def snap(p):
        if scale is None:
            return float(np.round(p))
        cands = [root + s + 12 * o for o in range(-2, 9) for s in scale]
        cands = np.array(cands, float)
        return float(cands[np.argmin(np.abs(cands - p))])

    target = np.copy(midi)
    for nt in notes:
        i0, i1 = int(nt['t0'] * sr), min(n, int(nt['t1'] * sr))
        if i1 <= i0:
            continue
        tgt = snap(nt['pitch'])
        loc = center[i0:i1]
        target[i0:i1] = tgt + (loc - nt['pitch']) * drift_keep + vib[i0:i1] * vibrato_keep
    # suaviza los bordes de nota para que no haya escalones
    target = _smooth(target, sr, 25.0)
    corr = np.clip(target - midi, -max_corr, max_corr) * strength
    corr = np.where(voiced, corr, 0.0)
    corr = _smooth(corr, sr, 18.0)
    return midi, voiced, corr


def retune(x, sr, tr, notes, **kw):
    """Aplica correccion de afinacion. Devuelve (audio, correccion_en_semitonos)."""
    n = len(x)
    midi, voiced, corr = tuning_target(tr, notes, n, sr, **kw)
    marks = pitch_marks(x, sr, midi, voiced)
    T = _periods(marks, sr, midi, voiced)
    ratio = 2.0 ** (corr / 12.0)
    return psola(x, sr, marks, T, ratio), corr


def transpose(x, sr, tr, semitones, formant=1.0, jitter_cents=0.0, seed=0,
              extra_corr=None):
    """Transpone la voz un intervalo fijo (opcionalmente sobre la curva afinada)."""
    n = len(x)
    midi, voiced = continuous_pitch(tr, n, sr)
    marks = pitch_marks(x, sr, midi, voiced)
    T = _periods(marks, sr, midi, voiced)
    c = np.full(n, float(semitones))
    if extra_corr is not None:
        c = c + extra_corr
    ratio = 2.0 ** (c / 12.0)
    return psola(x, sr, marks, T, ratio, formant=formant,
                 jitter_cents=jitter_cents, seed=seed)
