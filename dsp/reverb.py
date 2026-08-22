"""Reverb por conviolucion con respuestas al impulso sinteticas."""
import numpy as np
from scipy import signal
from . import core


def _band_decay(n, sr, rt60, lo, hi, rng, order=4):
    """Ruido filtrado a una banda con caida exponencial propia."""
    noise = rng.normal(0.0, 1.0, n)
    if lo <= 0:
        b = core.lowpass(noise, hi, sr, order)
    elif hi >= sr / 2 * 0.99:
        b = core.highpass(noise, lo, sr, order)
    else:
        b = core.bandpass(noise, lo, hi, sr, order)
    t = np.arange(n) / sr
    return b * 10 ** (-3.0 * t / max(rt60, 0.05))


def make_ir(sr, rt60=1.8, predelay_ms=18.0, size=1.0, damping=0.55,
            er_count=14, er_spread_ms=70.0, seed=0, width=1.0):
    """IR estereo: reflexiones tempranas discretas + cola difusa multibanda."""
    rng = np.random.default_rng(seed)
    n = int(sr * (rt60 * 1.25 + predelay_ms / 1000.0 + 0.05))
    ir = np.zeros((n, 2))

    # --- reflexiones tempranas ---
    pre = int(sr * predelay_ms / 1000.0)
    for c in range(2):
        r2 = np.random.default_rng(seed * 977 + c)
        times = np.sort(r2.uniform(0.004, er_spread_ms / 1000.0 * size, er_count))
        for k, tt in enumerate(times):
            i = pre + int(tt * sr)
            if i < n:
                amp = 0.62 * np.exp(-3.2 * tt / (er_spread_ms / 1000.0)) * r2.uniform(0.55, 1.0)
                ir[i, c] += amp * (1 if r2.random() > 0.35 else -1)

    # --- cola difusa: cada banda con su propio RT60 (aire + absorcion) ---
    bands = [(0.0, 250.0, 1.35), (250.0, 1200.0, 1.05),
             (1200.0, 4000.0, 0.72 - 0.25 * damping), (4000.0, sr / 2, 0.42 - 0.28 * damping)]
    tail_n = n - pre
    for c in range(2):
        tail = np.zeros(tail_n)
        for bi, (lo, hi, mul) in enumerate(bands):
            r3 = np.random.default_rng(seed * 131 + c * 17 + bi)
            tail += _band_decay(tail_n, sr, rt60 * max(mul, 0.12) * size, lo, hi, r3)
        # acumulacion de densidad: la cola crece durante los primeros 25 ms
        t = np.arange(tail_n) / sr
        tail *= np.clip(t / 0.025, 0, 1) ** 1.5
        ir[pre:, c] += tail * 0.5

    # --- anchura estereo: mezcla M/S ---
    m = (ir[:, 0] + ir[:, 1]) * 0.5
    s = (ir[:, 0] - ir[:, 1]) * 0.5 * width
    ir[:, 0], ir[:, 1] = m + s, m - s

    ir[:, 0] = core.fade(ir[:, 0], sr, 0.05, 60.0)
    ir[:, 1] = core.fade(ir[:, 1], sr, 0.05, 60.0)
    e = np.sqrt(np.sum(ir ** 2)) + 1e-9
    return ir / e * 1.2          # normaliza por energia -> nivel predecible


def convolve(x, ir):
    """Convoluciona mono -> estereo (o estereo -> estereo)."""
    if x.ndim == 1:
        L = signal.fftconvolve(x, ir[:, 0])[:len(x) + len(ir)]
        R = signal.fftconvolve(x, ir[:, 1])[:len(x) + len(ir)]
    else:
        L = signal.fftconvolve(x[:, 0], ir[:, 0])[:len(x) + len(ir)]
        R = signal.fftconvolve(x[:, 1], ir[:, 1])[:len(x) + len(ir)]
    n = max(len(L), len(R))
    return np.stack([core.pad_to(L, n), core.pad_to(R, n)], axis=1)


def send(x, sr, ir, level_db=-12.0, hpf=180.0, lpf=7200.0, predelay_ms=0.0):
    """Envio a reverb con filtrado del bus y pre-delay adicional."""
    d = int(sr * predelay_ms / 1000.0)
    src = np.concatenate([np.zeros(d), x]) if d else x
    src = core.highpass(src, hpf, sr, order=2)
    src = core.lowpass(src, lpf, sr, order=2)
    return convolve(src, ir) * core.db(level_db)
