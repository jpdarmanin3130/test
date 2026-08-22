"""Medicion de sonoridad segun ITU-R BS.1770-4 / EBU R128.

Sustituye a la aproximacion que se venia usando: filtro K real, bloques de
400 ms con 75 % de solape, puerta absoluta a -70 LUFS y puerta relativa a
-10 LU, mas rango de sonoridad (LRA) y pico real sobremuestreado.
"""
import numpy as np
from scipy import signal

# Coeficientes del filtro K a 48 kHz (BS.1770-4, tablas 1 y 2).
_K48 = dict(
    shelf_b=np.array([1.53512485958697, -2.69169618940638, 1.19839281085285]),
    shelf_a=np.array([1.0, -1.69065929318241, 0.73248077421585]),
    hp_b=np.array([1.0, -2.0, 1.0]),
    hp_a=np.array([1.0, -1.99004745483398, 0.99007225036621]),
)


def _k_coeffs(sr):
    """Reajusta los biquads a otra tasa conservando su respuesta."""
    if sr == 48000:
        return _K48
    # Se redisenan a partir de los parametros analogicos equivalentes.
    f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    K = np.tan(np.pi * f0 / sr)
    Vh = 10 ** (G / 20.0)
    Vb = Vh ** 0.4996667741545416
    a0 = 1.0 + K / Q + K * K
    shelf_b = np.array([(Vh + Vb * K / Q + K * K), 2.0 * (K * K - Vh),
                        (Vh - Vb * K / Q + K * K)]) / a0
    shelf_a = np.array([1.0, 2.0 * (K * K - 1.0) / a0, (1.0 - K / Q + K * K) / a0])
    f0 = 38.13547087602444
    Q = 0.5003270373238773
    K = np.tan(np.pi * f0 / sr)
    hp_b = np.array([1.0, -2.0, 1.0])
    hp_a = np.array([1.0, 2.0 * (K * K - 1.0) / (1.0 + K / Q + K * K),
                     (1.0 - K / Q + K * K) / (1.0 + K / Q + K * K)])
    return dict(shelf_b=shelf_b, shelf_a=shelf_a, hp_b=hp_b, hp_a=hp_a)


def k_filter(x, sr):
    c = _k_coeffs(sr)
    y = signal.lfilter(c['shelf_b'], c['shelf_a'], x, axis=0)
    return signal.lfilter(c['hp_b'], c['hp_a'], y, axis=0)


def _blocks(x, sr, block_s=0.400, overlap=0.75):
    """Potencia media ponderada por canal en cada bloque solapado."""
    st = np.atleast_2d(x.T).T if x.ndim > 1 else x[:, None]
    y = k_filter(st, sr)
    n = int(block_s * sr)
    hop = max(1, int(n * (1.0 - overlap)))
    if len(y) < n:
        return np.zeros(0)
    starts = np.arange(0, len(y) - n + 1, hop)
    # peso 1.0 para L y R (BS.1770 solo eleva los surround)
    return np.array([np.sum(np.mean(y[s:s + n] ** 2, axis=0)) for s in starts])


def integrated(x, sr):
    """Sonoridad integrada con doble puerta, en LUFS."""
    z = _blocks(x, sr)
    if len(z) == 0:
        return -np.inf
    with np.errstate(divide='ignore'):
        l = -0.691 + 10 * np.log10(np.maximum(z, 1e-20))
    keep = z[l > -70.0]
    if len(keep) == 0:
        return -np.inf
    rel = -0.691 + 10 * np.log10(np.mean(keep)) - 10.0
    keep2 = z[(l > -70.0) & (l > rel)]
    if len(keep2) == 0:
        return -np.inf
    return float(-0.691 + 10 * np.log10(np.mean(keep2)))


def short_term(x, sr):
    z = _blocks(x, sr, block_s=3.0, overlap=0.0)
    with np.errstate(divide='ignore'):
        return -0.691 + 10 * np.log10(np.maximum(z, 1e-20))


def lra(x, sr):
    """Rango de sonoridad (EBU Tech 3342), en LU."""
    z = _blocks(x, sr, block_s=3.0, overlap=2.0 / 3.0)
    if len(z) == 0:
        return 0.0
    with np.errstate(divide='ignore'):
        l = -0.691 + 10 * np.log10(np.maximum(z, 1e-20))
    keep = z[l > -70.0]
    if len(keep) == 0:
        return 0.0
    rel = -0.691 + 10 * np.log10(np.mean(keep)) - 20.0
    sel = l[(l > -70.0) & (l > rel)]
    if len(sel) < 2:
        return 0.0
    return float(np.percentile(sel, 95) - np.percentile(sel, 10))


def true_peak(x, sr, oversample=4):
    """Pico real por sobremuestreo, en dBTP."""
    up = signal.resample_poly(x, oversample, 1, axis=0)
    return float(20 * np.log10(np.max(np.abs(up)) + 1e-12))


def sample_peak(x):
    return float(20 * np.log10(np.max(np.abs(x)) + 1e-12))


def plr(x, sr):
    """Peak to loudness ratio: cuanta dinamica queda tras el master."""
    return true_peak(x, sr) - integrated(x, sr)


def report(x, sr, name=''):
    return dict(name=name, lufs=integrated(x, sr), lra=lra(x, sr),
                tp=true_peak(x, sr), sp=sample_peak(x), plr=plr(x, sr))
