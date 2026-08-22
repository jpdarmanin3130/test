"""Control de formantes independiente del tono, y ruido de aspiracion.

El desplazamiento de formantes por remuestreo de granos (PSOLA) se rompe por
encima de ~10 %. Para que una voz masculina lea como femenina hacen falta
+15..+25 %, asi que aqui se separa fuente y filtro: se estima la envolvente
espectral por cepstrum, se deforma en frecuencia y se vuelve a imponer sobre
el residuo original. Eso deja el tono intacto y mueve solo el timbre.
"""
import numpy as np

from . import core


def _envelope(logmag, n_fft, order):
    """Envolvente espectral por liftrado cepstral."""
    c = np.fft.irfft(logmag, n=n_fft)
    c[order:n_fft - order + 1] = 0.0
    return np.fft.rfft(c, n=n_fft).real


def warp(x, sr, factor=1.0, breath=0.0, tilt_db=0.0, n_fft=2048, order=44,
         seed=0, breath_hp=1200.0):
    """Deforma la envolvente espectral por 'factor' sin tocar el tono.

    factor > 1 acorta el tracto vocal (voz mas femenina o mas joven),
    factor < 1 lo alarga (voz mas grave y corpulenta).

    breath   mezcla ruido de aspiracion filtrado por la propia envolvente,
             que es la pista mas fuerte de que hay una persona cantando.
    tilt_db  inclina el espectro (dB entre 100 Hz y 8 kHz) para que cada
             cantante tenga su propio color y no sean clones.
    """
    if abs(factor - 1.0) < 1e-3 and breath <= 0 and abs(tilt_db) < 1e-3:
        return x
    rng = np.random.default_rng(seed)
    H = n_fft // 4
    win = np.hanning(n_fft + 1)[:n_fft]
    n = len(x)
    pad = np.concatenate([np.zeros(n_fft), x, np.zeros(2 * n_fft)])
    out = np.zeros(len(pad))
    wsum = np.zeros(len(pad))
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    k = np.arange(len(f))
    src = np.clip(k / max(factor, 1e-3), 0, len(f) - 1)      # env_warp(f) = env(f/factor)
    tilt = np.zeros(len(f))
    if abs(tilt_db) > 1e-3:
        lo, hi = 100.0, 8000.0
        tilt = tilt_db * np.clip(np.log2(np.maximum(f, 20.0) / lo) / np.log2(hi / lo), 0, 1)
    bmask = 1.0 / (1.0 + (breath_hp / np.maximum(f, 20.0)) ** 2)   # aspiracion: sobre todo agudos

    for s in range(0, len(pad) - n_fft, H):
        fr = pad[s:s + n_fft] * win
        S = np.fft.rfft(fr)
        mag = np.abs(S)
        if mag.max() < 1e-9:
            continue
        logmag = np.log(mag + 1e-10)
        env = _envelope(logmag, n_fft, order)
        env_w = np.interp(src, k, env)
        gain = np.exp(env_w - env) * 10 ** (tilt / 20.0)
        Y = S * gain
        if breath > 0:
            ph = rng.uniform(0, 2 * np.pi, len(f))
            amp = np.exp(env_w) * bmask * breath
            Y = Y + amp * np.exp(1j * ph)
        y = np.fft.irfft(Y, n=n_fft) * win
        out[s:s + n_fft] += y
        wsum[s:s + n_fft] += win ** 2
    out /= np.maximum(wsum, 1e-6)
    return out[n_fft:n_fft + n]


def aspiration(x, sr, amount=0.02, hp=1500.0, seed=0, follow_ms=25.0):
    """Ruido de respiracion que sigue la envolvente de la voz."""
    rng = np.random.default_rng(seed)
    env = core.envelope(x, sr, follow_ms, follow_ms * 3)
    nz = core.highpass(rng.normal(0.0, 1.0, len(x)), hp, sr, order=2)
    nz = core.lowpass(nz, 9000.0, sr, order=2)
    return x + nz * env * amount / (np.std(nz) + 1e-9)
