"""Coro gospel a capella derivado de la propia voz solista."""
import numpy as np
from . import core, analysis as A, psola as P


# Reparto SATB alrededor del solista. Los intervalos son perfectos
# (octavas, cuartas y quintas) porque la melodia es cromatica y sin centro
# tonal claro: asi el bloque suena enorme sin chocar con ninguna nota.
PARTS = [
    # nombre       interv  formante  takes  nivel_dB  pan_base
    ("bajo",         -12,     0.91,     2,    -7.5,     0.26),
    ("baritono",      -5,     0.96,     3,    -7.0,     0.46),
    ("tenor",          0,     1.00,     2,    -9.5,     0.58),
    ("contralto",      5,     1.05,     3,    -8.0,     0.64),
    ("contralto II",   7,     1.07,     3,    -8.0,     0.72),
    ("soprano",       12,     1.11,     3,   -10.5,     0.78),
]


def _drift(n, sr, cents, seed, hz=0.55):
    """Deriva lenta de entonacion: cada cantante flota un poco."""
    rng = np.random.default_rng(seed)
    m = max(8, int(n / sr * 6))
    knots = rng.normal(0.0, 1.0, m)
    d = np.interp(np.linspace(0, m - 1, n), np.arange(m), knots)
    lfo = np.sin(2 * np.pi * hz * np.arange(n) / sr + rng.uniform(0, 6.28))
    return (d * 0.75 + lfo * 0.25) * cents / 1200.0 * 12.0    # en semitonos


def voiced_mask(tr, n, sr, smooth_ms=45.0):
    """1 en las vocales, 0 en consonantes/silencio: el coro solo canta vocales."""
    ok = (~np.isnan(tr['midi'])).astype(float)
    v = np.interp(np.arange(n) / sr, tr['t'], ok, left=0, right=0)
    w = max(3, int(sr * smooth_ms / 1000.0)) | 1
    k = np.hanning(w)
    return np.convolve(v, k / k.sum(), mode='same')


def choir_mask(tr, notes, n, sr, min_dur=0.11, attack_ms=170.0, release_ms=420.0,
               tail_ms=260.0, floor=0.0):
    """Automatizacion del coro: entra en las notas tenidas y se va en los adornos.

    Cada nota aporta un peso segun su duracion y energia; despues se suaviza
    con ataque lento y cola larga para que el bloque respire en oleadas.
    """
    m = np.full(n, floor)
    for nt in notes:
        if nt['dur'] < min_dur:
            continue
        w = np.clip((nt['dur'] - min_dur) / 0.30, 0.35, 1.0)
        i0 = int(nt['t0'] * sr)
        i1 = min(n, int(nt['t1'] * sr) + int(sr * tail_ms / 1000.0))
        m[i0:i1] = np.maximum(m[i0:i1], w)
    a = np.exp(-1.0 / (sr * attack_ms / 1000.0))
    r = np.exp(-1.0 / (sr * release_ms / 1000.0))
    out = np.empty(n)
    e = 0.0
    step = 32                                   # tasa de control: suficiente y rapido
    ac, rc = a ** step, r ** step
    for i in range(0, n, step):
        v = m[i]
        co = ac if v > e else rc
        e = co * e + (1 - co) * v
        out[i:i + step] = e
    return np.clip(out, 0.0, 1.0)


def build(x, sr, tr, corr, mask, parts=PARTS, seed=11, verbose=True):
    """Renderiza el bloque coral completo y lo devuelve en estereo."""
    n = len(x)
    rng = np.random.default_rng(seed)
    vm = voiced_mask(tr, n, sr)
    out = np.zeros((n + sr // 2, 2))
    log = []
    for pi, (name, iv, formant, takes, lvl, pan_base) in enumerate(parts):
        for k in range(takes):
            s = int(rng.integers(1, 10 ** 6))
            detune = float(rng.uniform(-8.0, 8.0))
            delay = float(rng.uniform(5.0, 30.0))
            extra = corr + _drift(n, sr, cents=rng.uniform(5.0, 11.0), seed=s) \
                + detune / 100.0
            v = P.transpose(x, sr, tr, iv, formant=formant,
                            jitter_cents=float(rng.uniform(2.0, 5.0)),
                            seed=s, extra_corr=extra)
            v = v * vm                                   # solo vocales
            v = core.highpass(v, 90.0 if iv <= -12 else 130.0, sr, order=2)
            v = core.lowpass(v, 7600.0, sr, order=2)
            v = core.compress(v, sr, thresh_db=-22.0, ratio=2.6,
                              attack_ms=25.0, release_ms=180.0)
            v = v * mask * core.db(lvl - 20 * np.log10(max(takes, 1)) / 2.0)
            pan = pan_base * (1 if k % 2 == 0 else -1) * float(rng.uniform(0.82, 1.0))
            gl = np.cos((pan + 1) * np.pi / 4)
            gr = np.sin((pan + 1) * np.pi / 4)
            d = int(sr * delay / 1000.0)
            core.add_at(out[:, 0], v * gl, d)
            core.add_at(out[:, 1], v * gr, d)
            log.append((name, iv, formant, round(pan, 2), round(detune, 1), round(delay, 1)))
    if verbose:
        for r in log:
            print("   voz %-13s %+3d st  formante %.2f  pan %+.2f  detune %+.1fc  delay %.1fms" % r)
    return out[:n]
