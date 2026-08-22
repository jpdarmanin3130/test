"""Sintesis de palmas y colocacion sobre la rejilla ritmica."""
import numpy as np
from . import core


def one_clap(sr, seed=0, bright=1.0, decay=0.055, size=1.0):
    """Una palma: transitorio de ruido con formante resonante y cuerpo corto."""
    rng = np.random.default_rng(seed)
    n = int(sr * (decay * 4 + 0.03))
    t = np.arange(n) / sr
    noise = rng.normal(0.0, 1.0, n)

    # cuerpo resonante de la cavidad entre las manos
    f_res = rng.uniform(950.0, 1750.0) * bright / size
    body = core.bandpass(noise, f_res * 0.55, f_res * 2.6, sr, order=4)
    body = core.peaking(body, f_res, 9.0, 1.6, sr)
    body *= np.exp(-t / (decay * rng.uniform(0.85, 1.2)))

    # chasquido inicial (muy corto, agudo) acotado en banda: una palma real
    # no tiene energia util por encima de ~12 kHz
    snap = core.bandpass(noise, 3200.0 * bright, 11500.0, sr, order=2)
    snap *= np.exp(-t / 0.0045)

    # golpe grave de la palma de la mano
    thump = core.lowpass(noise, 320.0, sr, order=2) * np.exp(-t / 0.018)

    y = body * 1.0 + snap * 0.55 * bright + thump * 0.35 * size
    y = core.lowpass(y, 13000.0, sr, order=4)
    y[: int(sr * 0.0008)] *= np.linspace(0, 1, int(sr * 0.0008))
    return y / (np.max(np.abs(y)) + 1e-9)


def crowd_clap(sr, n_hands=11, spread_ms=17.0, seed=0, tightness=1.0):
    """Varias personas aplaudiendo a la vez: N palmas con dispersion temporal."""
    rng = np.random.default_rng(seed)
    sp = spread_ms / 1000.0 / max(tightness, 0.2)
    offs = np.abs(rng.normal(0.0, sp * 0.45, n_hands))
    offs[0] = 0.0
    n = int(sr * (0.45 + sp * 3))
    out = np.zeros((n, 2))
    for k in range(n_hands):
        c = one_clap(sr, seed=seed * 101 + k,
                     bright=float(rng.uniform(0.82, 1.22)),
                     decay=float(rng.uniform(0.035, 0.085)),
                     size=float(rng.uniform(0.88, 1.15)))
        lvl = 1.0 if k == 0 else float(rng.uniform(0.35, 0.8))
        pan = 0.0 if k == 0 else float(rng.uniform(-0.85, 0.85))
        gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
        p = int(offs[k] * sr)
        core.add_at(out[:, 0], c * lvl * gl, p)
        core.add_at(out[:, 1], c * lvl * gr, p)
    return out / (np.max(np.abs(out)) + 1e-9)


def backbeat_grid(bpm, phase, dur, beats_per_bar=4, hits=(1, 3)):
    """Tiempos de contratiempo (por defecto 2 y 4) dentro de la duracion."""
    beat = 60.0 / bpm
    bar = beat * beats_per_bar
    out = []
    b = phase - bar
    while b < dur + bar:
        for h in hits:
            t = b + h * beat
            if 0.0 <= t < dur:
                out.append(t)
        b += bar
    return sorted(out)


def render_claps(sr, times, dur, seed=7, humanize_ms=9.0, ghost_prob=0.35,
                 accent=(1.0, 0.86)):
    """Coloca palmas humanizadas, con fantasmas en corcheas y variacion de nivel."""
    rng = np.random.default_rng(seed)
    n = int(sr * dur) + sr
    out = np.zeros((n, 2))
    variants = [crowd_clap(sr, n_hands=int(rng.integers(9, 14)), seed=int(rng.integers(1, 9999)),
                           tightness=float(rng.uniform(0.85, 1.25))) for _ in range(6)]
    for i, t in enumerate(times):
        v = variants[int(rng.integers(0, len(variants)))]
        jitter = rng.normal(0.0, humanize_ms / 1000.0 / 2.5)
        lvl = accent[i % len(accent)] * float(rng.uniform(0.9, 1.06))
        p = int((t + jitter) * sr)
        core.add_at(out[:, 0], v[:, 0] * lvl, p)
        core.add_at(out[:, 1], v[:, 1] * lvl, p)
        if rng.random() < ghost_prob:                     # palma fantasma a contratiempo
            g = variants[int(rng.integers(0, len(variants)))]
            gt = t + (times[1] - times[0]) * 0.5 if len(times) > 1 else t + 0.4
            gp = int((gt + rng.normal(0, 0.006)) * sr)
            core.add_at(out[:, 0], g[:, 0] * 0.26, gp)
            core.add_at(out[:, 1], g[:, 1] * 0.26, gp)
    return out


def stomp(sr, seed=0, decay=0.10, size=1.0):
    """Pisada: golpe grave y corto de un pie contra el suelo."""
    rng = np.random.default_rng(seed)
    n = int(sr * (decay * 5 + 0.05))
    t = np.arange(n) / sr
    noise = rng.normal(0.0, 1.0, n)
    f = rng.uniform(58.0, 95.0) / size
    # cuerpo: seno grave con caida de tono, como una membrana golpeada
    sweep = f * (1.0 + 1.3 * np.exp(-t / 0.020))
    body = np.sin(2 * np.pi * np.cumsum(sweep) / sr) * np.exp(-t / (decay * rng.uniform(0.8, 1.2)))
    knock = core.bandpass(noise, 180.0, 1400.0, sr, order=2) * np.exp(-t / 0.012)
    dust = core.bandpass(noise, 2000.0, 7000.0, sr, order=2) * np.exp(-t / 0.006)
    y = body * 1.0 + knock * 0.45 + dust * 0.15
    y[: int(sr * 0.001)] *= np.linspace(0, 1, int(sr * 0.001))
    return y / (np.max(np.abs(y)) + 1e-9)


def groove(sr, bpm, phase, dur, seed=7, beats_per_bar=4, energy=1.0,
           build_bars=2.0, humanize_ms=11.0):
    """Patron completo de palmas y pisadas al estilo gospel.

    Pisada en 1 y 3, palma en 2 y 4, corcheas fantasma entre medias, y
    remates de semicorchea al final de cada cuatro compases. La densidad
    entra progresivamente durante los primeros compases para que el tema
    arranque y no aparezca todo de golpe.
    """
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = beat * beats_per_bar
    n = int(sr * dur) + sr
    claps_buf = np.zeros((n, 2))
    stomp_buf = np.zeros((n, 2))

    variants = [crowd_clap(sr, n_hands=int(rng.integers(10, 16)),
                           seed=int(rng.integers(1, 9999)),
                           tightness=float(rng.uniform(0.85, 1.3))) for _ in range(8)]
    stomps = [stomp(sr, seed=int(rng.integers(1, 9999)),
                    size=float(rng.uniform(0.9, 1.15))) for _ in range(4)]

    def place(buf, snd, t, lvl):
        if t < 0 or t >= dur:
            return
        j = rng.normal(0.0, humanize_ms / 1000.0 / 2.5)
        p = int((t + j) * sr)
        core.add_at(buf[:, 0], snd[:, 0] * lvl if snd.ndim > 1 else snd * lvl * 0.71, p)
        core.add_at(buf[:, 1], snd[:, 1] * lvl if snd.ndim > 1 else snd * lvl * 0.71, p)

    b = phase
    bar_i = 0
    while b < dur + bar:
        ramp = np.clip(bar_i / max(build_bars, 0.01), 0.35, 1.0) * energy
        for beat_i in range(beats_per_bar):
            t = b + beat_i * beat
            if beat_i % 2 == 0:                       # 1 y 3: pisada
                place(stomp_buf, stomps[int(rng.integers(0, len(stomps)))], t,
                      (1.0 if beat_i == 0 else 0.8) * ramp)
            else:                                     # 2 y 4: palma
                place(claps_buf, variants[int(rng.integers(0, len(variants)))], t,
                      (1.0 if beat_i == 1 else 0.94) * ramp)
            # corcheas fantasma: el motor que da el ritmo
            if ramp > 0.6 and rng.random() < 0.72:
                place(claps_buf, variants[int(rng.integers(0, len(variants)))],
                      t + beat * 0.5, 0.30 * ramp * float(rng.uniform(0.8, 1.2)))
        # remate de semicorcheas cada cuatro compases
        if bar_i > 0 and (bar_i + 1) % 4 == 0 and ramp > 0.8:
            for k in (2.0, 2.25, 2.5, 2.75):
                place(claps_buf, variants[int(rng.integers(0, len(variants)))],
                      b + 3 * beat + (k - 2.0) * beat, 0.55 * ramp)
        b += bar
        bar_i += 1
    return claps_buf, stomp_buf
