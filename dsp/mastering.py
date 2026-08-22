"""Cadena de mastering: correccion, multibanda, color, ancho y limitacion.

Trabaja sobre una premezcla con margen. Nada de esto intenta arreglar la
mezcla: corrige lo que sobra, iguala el reparto de energia entre bandas,
da color y entrega al nivel y al pico real que pide cada destino.
"""
import numpy as np
from scipy import signal

from . import core, loudness as L


# ------------------------------------------------------------ herramientas
def dc_block(x, sr):
    return core.highpass(x, 12.0, sr, order=2)


def ms_encode(st):
    m = (st[:, 0] + st[:, 1]) * 0.5
    s = (st[:, 0] - st[:, 1]) * 0.5
    return m, s


def ms_decode(m, s):
    return np.stack([m + s, m - s], axis=1)


def mono_bass(st, sr, freq=120.0):
    """Los graves al centro: mas pegada y sin problemas de fase al sumar."""
    m, s = ms_encode(st)
    s = core.highpass(s, freq, sr, order=4)      # quita el lateral solo en graves
    return ms_decode(m, s)


def lr4(x, sr, freq):
    """Cruce Linkwitz-Riley de 4o orden: devuelve (grave, agudo)."""
    lp = signal.butter(2, np.clip(freq / (sr / 2), 1e-5, 0.999), 'low', output='sos')
    hp = signal.butter(2, np.clip(freq / (sr / 2), 1e-5, 0.999), 'high', output='sos')
    low = signal.sosfilt(lp, signal.sosfilt(lp, x))
    high = signal.sosfilt(hp, signal.sosfilt(hp, x))
    return low, high


def split4(x, sr, f1=120.0, f2=750.0, f3=4500.0):
    """Cuatro bandas por reconstruccion complementaria (suma exacta a la entrada)."""
    lp1 = _lp(x, sr, f1)
    lp2 = _lp(x, sr, f2)
    lp3 = _lp(x, sr, f3)
    return lp1, lp2 - lp1, lp3 - lp2, x - lp3


def _lp(x, sr, f):
    sos = signal.butter(2, np.clip(f / (sr / 2), 1e-5, 0.999), 'low', output='sos')
    return signal.sosfilt(sos, signal.sosfilt(sos, x))


# --------------------------------------------------------------- correccion
def find_resonances(x, sr, n=4, min_excess_db=3.0, oct_frac=6.0):
    """Busca picos estrechos que sobresalen del contorno espectral suavizado."""
    N = 1 << 15
    win = np.hanning(N)
    acc = np.zeros(N // 2 + 1)
    c = 0
    for s in range(0, max(1, len(x) - N), N // 2):
        acc += np.abs(np.fft.rfft(x[s:s + N] * win)) ** 2
        c += 1
    acc /= max(c, 1)
    f = np.fft.rfftfreq(N, 1.0 / sr)
    d = 10 * np.log10(acc + 1e-20)
    # contorno suave en escala logaritmica de frecuencia
    sm = np.copy(d)
    for i in range(len(f)):
        if f[i] < 60 or f[i] > 12000:
            continue
        lo, hi = f[i] / 2 ** (1 / oct_frac), f[i] * 2 ** (1 / oct_frac)
        sel = (f >= lo) & (f <= hi)
        if sel.sum() > 2:
            sm[i] = np.median(d[sel])
    ex = d - sm
    band = (f > 80) & (f < 9000)
    out = []
    idx = np.argsort(-np.where(band, ex, -1e9))
    for i in idx:
        if ex[i] < min_excess_db:
            break
        if any(abs(np.log2(f[i] / g[0])) < 1.0 / 3.0 for g in out):
            continue
        out.append((float(f[i]), float(ex[i])))
        if len(out) >= n:
            break
    return out


def tame_resonances(st, sr, res, max_cut=3.5, q=5.0):
    """Notches suaves y estrechos sobre las resonancias encontradas."""
    y = st.copy()
    for f0, ex in res:
        cut = -min(max_cut, (ex - 2.0) * 0.6)
        if cut > -0.5:
            continue
        for c in range(2):
            y[:, c] = core.peaking(y[:, c], f0, cut, q, sr)
    return y


# --------------------------------------------------------------- multibanda
def multiband(st, sr, bands=None, f1=120.0, f2=750.0, f3=4500.0):
    """Compresion por bandas. bands: lista de (umbral, ratio, ataque, relajacion, ganancia)."""
    if bands is None:
        bands = [(-26.0, 1.8, 30.0, 220.0, 0.0),     # graves: sujeta el bajo y las pisadas
                 (-24.0, 1.6, 25.0, 180.0, 0.0),     # medios graves: cuerpo de la voz
                 (-24.0, 1.5, 15.0, 140.0, 0.0),     # medios: presencia
                 (-28.0, 1.4, 8.0, 110.0, 0.0)]      # agudos: aire y palmas
    out = np.zeros_like(st)
    for c in range(2):
        parts = split4(st[:, c], sr, f1, f2, f3)
        acc = np.zeros(len(st))
        for p, (th, ra, at, re, g) in zip(parts, bands):
            acc += core.compress(p, sr, th, ra, at, re) * core.db(g)
        out[:, c] = acc
    return out


def band_width(st, sr, low_w=0.85, mid_w=1.0, high_w=1.25, f1=250.0, f2=3000.0):
    """Ancho estereo por bandas: graves centrados, agudos abiertos."""
    m, s = ms_encode(st)
    s_lo = _lp(s, sr, f1)
    s_hi = s - _lp(s, sr, f2)
    s_mid = s - s_lo - s_hi
    return ms_decode(m, s_lo * low_w + s_mid * mid_w + s_hi * high_w)


# -------------------------------------------------------------------- color
def tape(st, drive=1.0, mix=0.5, bias=0.02):
    """Saturacion suave asimetrica: comprime picos y anade armonicos pares."""
    y = np.tanh((st + bias) * drive) - np.tanh(bias * drive)
    y = y / np.tanh(drive)
    return st * (1 - mix) + y * mix


# --------------------------------------------------------------- limitacion
def tp_limiter(st, sr, ceiling_db=-1.0, oversample=4, lookahead_ms=1.5,
               release_ms=120.0, passes=2):
    """Limitador que mide y controla el pico REAL, no el pico por muestra.

    Trabaja sobre la senal sobremuestreada, asi que los picos que aparecen
    entre muestras (los que hacen recortar a los conversores y a los
    codecs con perdida) tambien quedan por debajo del techo.
    """
    from scipy.ndimage import maximum_filter1d, minimum_filter1d
    ceil = core.db(ceiling_db)
    up = signal.resample_poly(st, oversample, 1, axis=0)
    sr_up = sr * oversample
    la = max(1, int(sr_up * lookahead_ms / 1000.0))
    y = np.stack([np.concatenate([np.zeros(la), up[:-la, c]]) for c in range(2)], axis=1)
    rel = np.exp(-1.0 / (sr_up * release_ms / 1000.0))
    for _ in range(passes):
        peak = maximum_filter1d(np.max(np.abs(y), axis=1), size=2 * la + 1, mode='nearest')
        g = minimum_filter1d(np.minimum(1.0, ceil / (peak + 1e-12)),
                             size=2 * la + 1, mode='nearest')
        d = max(1, int(sr_up * release_ms / 1000.0 / 8))
        blk = g[:(len(g) // d) * d].reshape(-1, d).min(axis=1)
        env = np.empty_like(blk)
        e = 1.0
        rc = rel ** d
        for i in range(len(blk)):
            e = blk[i] if blk[i] < e else rc * e + (1 - rc) * blk[i]
            env[i] = e
        gg = np.minimum(g, np.interp(np.arange(len(g)),
                                     (np.arange(len(blk)) + 0.5) * d, env))
        k = np.hanning(2 * la + 1)
        y = y * np.convolve(gg, k / k.sum(), mode='same')[:, None]
    out = signal.resample_poly(y, 1, oversample, axis=0)
    # el remuestreo de bajada puede devolver algo de pico: red de seguridad
    return np.clip(out, -ceil, ceil)


def dither(x, bits=16, shaped=True, seed=0):
    """TPDF con conformado de ruido de primer orden para 16 bits."""
    rng = np.random.default_rng(seed)
    q = 2.0 ** -(bits - 1)
    n = rng.random(x.shape) - rng.random(x.shape)     # triangular
    if not shaped:
        return x + n * q
    y = np.empty_like(x)
    err = np.zeros(x.shape[1] if x.ndim > 1 else 1)
    for i in range(len(x)):
        v = x[i] + n[i] * q + err * 0.85
        r = np.round(v / q) * q
        err = v - r
        y[i] = r
    return y


# ---------------------------------------------------------------- objetivo
def hit_target(st, sr, lufs_target=-14.0, ceiling_db=-1.0, tol=0.10, iters=8):
    """Ajusta ganancia y limita hasta caer en el objetivo de sonoridad.

    Limitar cambia la sonoridad, asi que no basta con una ganancia calculada
    de una vez: se itera midiendo el resultado real de cada pasada.
    """
    g = lufs_target - L.integrated(st, sr)
    out = st
    for _ in range(iters):
        out = tp_limiter(st * core.db(g), sr, ceiling_db)
        cur = L.integrated(out, sr)
        err = lufs_target - cur
        if abs(err) < tol:
            break
        g += err * 0.9
    return out, g
