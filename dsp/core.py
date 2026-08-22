"""Bloques basicos de DSP: filtros, dinamica, saturacion, utilidades."""
import numpy as np
from scipy import signal


# ----------------------------------------------------------------- filtros
def _sos(kind, cutoff, sr, order=4, q=0.707):
    nyq = sr / 2.0
    if kind in ("low", "high"):
        return signal.butter(order, np.clip(cutoff / nyq, 1e-5, 0.999), btype=kind, output="sos")
    if kind == "band":
        lo, hi = cutoff
        return signal.butter(order, [np.clip(lo / nyq, 1e-5, 0.998), np.clip(hi / nyq, 1e-4, 0.999)],
                             btype="band", output="sos")
    raise ValueError(kind)


def highpass(x, f, sr, order=4):
    return signal.sosfilt(_sos("high", f, sr, order), x)


def lowpass(x, f, sr, order=4):
    return signal.sosfilt(_sos("low", f, sr, order), x)


def bandpass(x, lo, hi, sr, order=4):
    return signal.sosfilt(_sos("band", (lo, hi), sr, order), x)


def peaking(x, f0, gain_db, q, sr):
    """EQ campana bicuadratica (RBJ cookbook)."""
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * np.pi * f0 / sr
    alpha = np.sin(w0) / (2 * q)
    b = np.array([1 + alpha * A, -2 * np.cos(w0), 1 - alpha * A])
    a = np.array([1 + alpha / A, -2 * np.cos(w0), 1 - alpha / A])
    return signal.lfilter(b / a[0], a / a[0], x)


def shelf(x, f0, gain_db, sr, kind="high", s=0.9):
    A = 10 ** (gain_db / 40.0)
    w0 = 2 * np.pi * f0 / sr
    cw, sw = np.cos(w0), np.sin(w0)
    alpha = sw / 2 * np.sqrt((A + 1 / A) * (1 / s - 1) + 2)
    tsa = 2 * np.sqrt(A) * alpha
    if kind == "high":
        b = np.array([A * ((A + 1) + (A - 1) * cw + tsa),
                      -2 * A * ((A - 1) + (A + 1) * cw),
                      A * ((A + 1) + (A - 1) * cw - tsa)])
        a = np.array([(A + 1) - (A - 1) * cw + tsa,
                      2 * ((A - 1) - (A + 1) * cw),
                      (A + 1) - (A - 1) * cw - tsa])
    else:
        b = np.array([A * ((A + 1) - (A - 1) * cw + tsa),
                      2 * A * ((A - 1) - (A + 1) * cw),
                      A * ((A + 1) - (A - 1) * cw - tsa)])
        a = np.array([(A + 1) + (A - 1) * cw + tsa,
                      -2 * ((A - 1) + (A + 1) * cw),
                      (A + 1) + (A - 1) * cw - tsa])
    return signal.lfilter(b / a[0], a / a[0], x)


# ---------------------------------------------------------------- dinamica
def envelope(x, sr, attack_ms=5.0, release_ms=60.0):
    """Seguidor de envolvente ataque/relajacion, calculado a tasa de control.

    Trabaja sobre el pico por bloque y despues interpola: mismo resultado
    audible que muestra a muestra pero dos ordenes de magnitud mas rapido.
    """
    a = np.abs(x)
    d = max(1, int(sr * min(attack_ms, release_ms) / 1000.0 / 4.0))
    if d > 1:
        n = (len(a) // d) * d
        blk = a[:n].reshape(-1, d).max(axis=1)
        if n < len(a):
            blk = np.append(blk, a[n:].max())
    else:
        blk = a
    csr = sr / float(d)
    ax = np.exp(-1.0 / max(1e-6, csr * attack_ms / 1000.0))
    rx = np.exp(-1.0 / max(1e-6, csr * release_ms / 1000.0))
    out = np.empty_like(blk)
    e = 0.0
    for i in range(len(blk)):
        co = ax if blk[i] > e else rx
        e = co * e + (1 - co) * blk[i]
        out[i] = e
    if d == 1:
        return out
    xi = (np.arange(len(blk)) + 0.5) * d
    return np.interp(np.arange(len(a)), xi, out)


def compress(x, sr, thresh_db=-18.0, ratio=3.0, attack_ms=8.0, release_ms=120.0,
             knee_db=6.0, makeup_db=0.0):
    env = envelope(x, sr, attack_ms, release_ms)
    ldb = 20 * np.log10(env + 1e-9)
    over = ldb - thresh_db
    # rodilla suave
    g = np.zeros_like(over)
    hard = over > knee_db / 2
    soft = (over > -knee_db / 2) & (~hard)
    g[hard] = over[hard] * (1.0 / ratio - 1.0)
    if knee_db > 0:
        d = over[soft] + knee_db / 2
        g[soft] = (1.0 / ratio - 1.0) * d * d / (2 * knee_db)
    return x * 10 ** ((g + makeup_db) / 20.0)


def deess(x, sr, freq=5200.0, thresh_db=-30.0, ratio=4.0, amount=1.0):
    """Compresion dependiente de banda sobre las sibilantes."""
    hi = highpass(x, freq, sr, order=2)
    env = envelope(hi, sr, 1.0, 40.0)
    ldb = 20 * np.log10(env + 1e-9)
    g = np.minimum(0.0, (ldb - thresh_db) * (1.0 / ratio - 1.0)) * amount
    return (x - hi) + hi * 10 ** (g / 20.0)


def gate_expand(x, sr, thresh_db=-48.0, ratio=2.5, attack_ms=3.0, release_ms=120.0):
    env = envelope(x, sr, attack_ms, release_ms)
    ldb = 20 * np.log10(env + 1e-9)
    under = np.minimum(0.0, ldb - thresh_db)
    return x * 10 ** (under * (ratio - 1.0) / 20.0)


# ------------------------------------------------------------- saturacion
def saturate(x, drive=1.5, mix=1.0):
    y = np.tanh(x * drive) / np.tanh(drive)
    return x * (1 - mix) + y * mix


def exciter(x, sr, freq=3500.0, amount=0.25):
    """Genera armonicos por encima del techo de banda de la fuente."""
    hi = highpass(x, freq, sr, order=2)
    h = np.abs(hi) * np.sign(hi) * 0.0
    h = hi * hi * np.sign(hi)          # distorsion de 2o orden -> armonicos nuevos
    h = highpass(h, freq * 1.4, sr, order=2)
    h = lowpass(h, 16000.0, sr, order=4)
    m = np.max(np.abs(h)) + 1e-9
    return x + (h / m) * np.max(np.abs(x)) * amount


# -------------------------------------------------------------- utilidades
def db(g):
    return 10 ** (g / 20.0)


def norm(x, peak=0.99):
    m = np.max(np.abs(x)) + 1e-12
    return x * (peak / m)


def fade(x, sr, ms_in=10.0, ms_out=40.0):
    x = x.copy()
    n_in = min(int(sr * ms_in / 1000), len(x) // 2)
    n_out = min(int(sr * ms_out / 1000), len(x) // 2)
    if n_in > 1:
        x[:n_in] *= np.linspace(0, 1, n_in) ** 2
    if n_out > 1:
        x[-n_out:] *= np.linspace(1, 0, n_out) ** 2
    return x


def pad_to(x, n):
    if len(x) >= n:
        return x[:n]
    return np.concatenate([x, np.zeros(n - len(x))])


def add_at(dst, src, pos):
    """Suma src dentro de dst empezando en la muestra pos (recorta bordes)."""
    if pos >= len(dst):
        return
    if pos < 0:
        src = src[-pos:]
        pos = 0
    n = min(len(src), len(dst) - pos)
    if n > 0:
        dst[pos:pos + n] += src[:n]


def lufs_ish(x, sr):
    """Sonoridad integrada aproximada (K-weighting simplificado)."""
    y = shelf(x, 1500.0, 4.0, sr, "high")
    y = highpass(y, 60.0, sr, order=2)
    b = int(0.4 * sr)
    h = int(b / 4)
    blocks = [np.mean(y[i:i + b] ** 2) for i in range(0, max(1, len(y) - b), h)]
    blocks = np.array([bb for bb in blocks if bb > 0])
    if len(blocks) == 0:
        return -70.0
    loud = -0.691 + 10 * np.log10(blocks)
    keep = blocks[loud > (np.max(loud) - 20)]
    return -0.691 + 10 * np.log10(np.mean(keep))
