"""Coro gospel mixto derivado de la voz solista.

Seis partes, tres de hombre y tres de mujer, con varias tomas cada una. Lo
que separa un coro creible de un simple doblador transpuesto son cuatro
cosas, y las cuatro estan aqui:

  - formantes propios de cada registro, movidos aparte del tono
  - vibrato con su ritmo, su profundidad y su retardo de entrada
  - scoop: los cantantes entran desde debajo de la nota y suben
  - aire de respiracion filtrado por el propio tracto vocal
"""
import numpy as np

from . import core, analysis as A, formant as F, harmony as H, psola as P


# home/lo/hi en MIDI. pref = grado del acorde que prefiere esa parte
# (0 fundamental, 1 tercera, 2 quinta, 3 septima).
GOSPEL_PARTS = [
    dict(name='bajo',      voz='hombre', home=43, lo=38, hi=48, pref=0, max_shift=16,
         formant=0.86, breath=0.003, tilt=-2.0, takes=3, level=-5.5, pan=0.28,
         vib_rate=(4.4, 5.4), vib_depth=(10, 22), scoop=(30, 60)),
    dict(name='baritono',  voz='hombre', home=50, lo=45, hi=55, pref=2, max_shift=13,
         formant=0.92, breath=0.004, tilt=-1.0, takes=3, level=-5.0, pan=0.44,
         vib_rate=(4.8, 5.8), vib_depth=(14, 28), scoop=(35, 70)),
    dict(name='tenor',     voz='hombre', home=56, lo=51, hi=61, pref=1, max_shift=11,
         formant=0.98, breath=0.005, tilt=0.0, takes=3, level=-5.5, pan=0.56,
         vib_rate=(5.0, 6.2), vib_depth=(18, 34), scoop=(40, 80)),
    dict(name='contralto', voz='mujer',  home=60, lo=56, hi=66, pref=1, max_shift=13,
         formant=1.14, breath=0.011, tilt=1.0, takes=3, level=-5.5, pan=0.62,
         vib_rate=(5.2, 6.4), vib_depth=(22, 42), scoop=(40, 85)),
    dict(name='mezzo',     voz='mujer',  home=64, lo=59, hi=69, pref=2, max_shift=15,
         formant=1.19, breath=0.013, tilt=1.8, takes=3, level=-6.0, pan=0.72,
         vib_rate=(5.4, 6.6), vib_depth=(26, 48), scoop=(45, 90)),
    dict(name='soprano',   voz='mujer',  home=69, lo=64, hi=74, pref=0, max_shift=17,
         formant=1.24, breath=0.015, tilt=2.6, takes=3, level=-7.0, pan=0.80,
         vib_rate=(5.6, 6.8), vib_depth=(28, 55), scoop=(50, 95)),
]


# ------------------------------------------------------------- expresion
def note_age(notes, n, sr):
    """Tiempo transcurrido dentro de la nota actual, muestra a muestra."""
    age = np.full(n, 9.0)
    for nt in notes:
        i0, i1 = int(nt['t0'] * sr), min(n, int(nt['t1'] * sr))
        if i1 > i0:
            age[i0:i1] = np.arange(i1 - i0) / sr
    return age


def vibrato(n, sr, age, rate, depth_cents, onset_s=0.22, rise_s=0.30, seed=0):
    """Vibrato que arranca despues del ataque y entra en rampa."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / sr
    # el ritmo del vibrato tampoco es constante en una persona real
    wob = 1.0 + 0.06 * np.sin(2 * np.pi * 0.37 * t + rng.uniform(0, 6.28))
    ph = 2 * np.pi * rate * np.cumsum(wob) / sr + rng.uniform(0, 6.28)
    ramp = np.clip((age - onset_s) / rise_s, 0.0, 1.0)
    return (depth_cents / 100.0) * np.sin(ph) * ramp


def scoop(age, depth_cents, tau_s=0.070):
    """Entrada desde debajo de la nota, resolviendo hacia arriba."""
    return -(depth_cents / 100.0) * np.exp(-np.maximum(age, 0.0) / tau_s)


def drift(n, sr, cents, seed, hz=0.5):
    """Deriva lenta de entonacion: cada cantante flota un poco."""
    rng = np.random.default_rng(seed)
    m = max(8, int(n / sr * 5))
    d = np.interp(np.linspace(0, m - 1, n), np.arange(m), rng.normal(0, 1, m))
    lfo = np.sin(2 * np.pi * hz * np.arange(n) / sr + rng.uniform(0, 6.28))
    return (d * 0.7 + lfo * 0.3) * cents / 100.0


def shimmer(n, sr, amount, seed, hz=3.1):
    """Micro variacion de intensidad: ninguna voz sostiene un nivel plano."""
    rng = np.random.default_rng(seed)
    m = max(8, int(n / sr * 8))
    d = np.interp(np.linspace(0, m - 1, n), np.arange(m), rng.normal(0, 1, m))
    lfo = np.sin(2 * np.pi * hz * np.arange(n) / sr + rng.uniform(0, 6.28))
    return 1.0 + amount * (0.65 * d + 0.35 * lfo)


# ----------------------------------------------------------- automatismos
def voiced_mask(tr, n, sr, smooth_ms=45.0):
    """1 en las vocales, 0 en consonantes y silencio."""
    ok = (~np.isnan(tr['midi'])).astype(float)
    v = np.interp(np.arange(n) / sr, tr['t'], ok, left=0, right=0)
    w = max(3, int(sr * smooth_ms / 1000.0)) | 1
    k = np.hanning(w)
    return np.convolve(v, k / k.sum(), mode='same')


def choir_mask(tr, notes, n, sr, min_dur=0.13, attack_ms=90.0, release_ms=320.0,
               tail_ms=200.0, floor=0.0):
    """Automatizacion del coro: entra en las notas tenidas, sale en los adornos."""
    m = np.full(n, floor)
    for nt in notes:
        if nt['dur'] < min_dur:
            continue
        w = np.clip((nt['dur'] - min_dur) / 0.30, 0.40, 1.0)
        i0 = int(nt['t0'] * sr)
        i1 = min(n, int(nt['t1'] * sr) + int(sr * tail_ms / 1000.0))
        m[i0:i1] = np.maximum(m[i0:i1], w)
    step = 32
    a = np.exp(-1.0 / (sr * attack_ms / 1000.0)) ** step
    r = np.exp(-1.0 / (sr * release_ms / 1000.0)) ** step
    out = np.empty(n)
    e = 0.0
    for i in range(0, n, step):
        v = m[i]
        co = a if v > e else r
        e = co * e + (1 - co) * v
        out[i:i + step] = e
    return np.clip(out, 0.0, 1.0)


def beat_accent(n, sr, bpm, phase, amount=0.22, decay_ms=110.0, subdiv=1):
    """Empuje ritmico: pequeno realce en cada pulso para que el coro respire a tiempo."""
    if amount <= 0 or bpm <= 0:
        return np.ones(n)
    step = 60.0 / bpm / subdiv
    pulse = np.zeros(n)
    t = phase
    while t < n / sr:
        i = int(t * sr)
        if 0 <= i < n:
            pulse[i] = 1.0
        t += step
    d = np.exp(-np.arange(int(sr * decay_ms / 1000.0) + 1) / (sr * decay_ms / 4000.0))
    env = np.convolve(pulse, d)[:n]
    return 1.0 + amount * np.clip(env, 0, 1)


# ---------------------------------------------------------------- render
def plan(notes, key, parts=GOSPEL_PARTS, lead_snap=None):
    """Elige los acordes y reparte las notas entre las partes."""
    chords = H.choose_chords(notes, key)
    spec = [(p['name'], p['home'], p['lo'], p['hi'], p['pref']) for p in parts]
    targets = H.voice_parts(notes, chords, key, spec, lead_snap=lead_snap)
    # ninguna parte puede alejarse mas de max_shift del solista: por encima de
    # eso el PSOLA empieza a sonar sintetico
    for p in parts:
        tg = targets[p['name']]
        for i, nt in enumerate(notes):
            lead = round(nt['pitch'])
            lim = p['max_shift']
            while tg[i] - lead > lim:
                tg[i] -= 12
            while lead - tg[i] > lim:
                tg[i] += 12
    return chords, targets


def build(x, sr, tr, notes, corr, mask, key, parts=GOSPEL_PARTS, seed=11,
          bpm=None, phase=0.0, accent=0.22, verbose=True):
    """Renderiza el coro completo en estereo."""
    n = len(x)
    rng = np.random.default_rng(seed)
    lead_midi, _ = P.continuous_pitch(tr, n, sr)
    lead_tuned = lead_midi + corr
    age = note_age(notes, n, sr)
    vm = voiced_mask(tr, n, sr)
    acc = beat_accent(n, sr, bpm, phase, accent) if bpm else np.ones(n)

    chords, targets = plan(notes, key, parts)
    out = np.zeros((n + sr // 2, 2))
    log = []
    for p in parts:
        iv = H.interval_curve(notes, targets[p['name']], lead_tuned, n, sr)
        for k in range(p['takes']):
            s = int(rng.integers(1, 10 ** 6))
            det = float(rng.uniform(-9.0, 9.0)) / 100.0
            dly = float(rng.uniform(6.0, 34.0))
            vr = float(rng.uniform(*p['vib_rate']))
            vd = float(rng.uniform(*p['vib_depth']))
            sc = float(rng.uniform(*p['scoop']))
            extra = (corr + iv + det
                     + vibrato(n, sr, age, vr, vd, onset_s=rng.uniform(0.16, 0.34),
                               rise_s=rng.uniform(0.22, 0.42), seed=s)
                     + scoop(age, sc, tau_s=rng.uniform(0.05, 0.10))
                     + drift(n, sr, rng.uniform(4.0, 9.0), s))
            v = P.transpose(x, sr, tr, 0.0, formant=1.0,
                            jitter_cents=float(rng.uniform(1.5, 4.0)),
                            seed=s, extra_corr=extra)
            v = F.warp(v, sr, factor=p['formant'] * float(rng.uniform(0.985, 1.015)),
                       breath=p['breath'] * float(rng.uniform(0.7, 1.3)),
                       tilt_db=p['tilt'] + float(rng.uniform(-1.0, 1.0)), seed=s)
            v = v * vm * shimmer(n, sr, 0.10, s)
            v = core.highpass(v, 70.0 if p['home'] < 46 else 120.0, sr, order=2)
            v = core.lowpass(v, 8200.0, sr, order=2)
            v = core.compress(v, sr, thresh_db=-24.0, ratio=2.8,
                              attack_ms=18.0, release_ms=160.0)
            v = v * mask * acc * core.db(p['level'] - 10 * np.log10(p['takes']))
            pan = p['pan'] * (1 if k % 2 == 0 else -1) * float(rng.uniform(0.80, 1.0))
            gl, gr = np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)
            d = int(sr * dly / 1000.0)
            core.add_at(out[:, 0], v * gl, d)
            core.add_at(out[:, 1], v * gr, d)
            log.append((p['name'], p['voz'], p['formant'], round(pan, 2), vr, vd, sc, dly))
    if verbose:
        print("   %-10s %-7s %-8s %-6s %-7s %-8s %-7s %s"
              % ("parte", "voz", "formante", "pan", "vib Hz", "vib c", "scoop", "delay"))
        for r in log:
            print("   %-10s %-7s %-8.2f %+-6.2f %-7.1f %-8.0f %-7.0f %.0f ms" % r)
    return out[:n], chords, targets
