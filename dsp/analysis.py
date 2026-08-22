"""Analisis de la voz: f0 robusto, segmentacion en notas, onsets y tempo."""
import numpy as np
from scipy import signal
from . import core

NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def hz2midi(f):
    return 69.0 + 12.0 * np.log2(np.maximum(np.asarray(f, float), 1e-6) / 440.0)


def midi2hz(m):
    return 440.0 * 2.0 ** ((np.asarray(m, float) - 69.0) / 12.0)


def note_name(m):
    i = int(round(m))
    return f"{NAMES[i % 12]}{i // 12 - 1}"


# ------------------------------------------------------------------- YIN
def yin(sig, sr, fmin=70.0, fmax=520.0, win=0.040, hop=0.005, thr=0.15, rms_gate=0.006):
    """Estimador de f0 YIN con diferencia normalizada acumulada."""
    W, H = int(win * sr), int(hop * sr)
    tmin, tmax = max(2, int(sr / fmax)), int(sr / fmin)
    n = 1
    while n < 2 * (W + tmax):
        n *= 2
    times, f0, conf, rms = [], [], [], []
    for s in range(0, max(1, len(sig) - W - tmax), H):
        fr, seg = sig[s:s + W], sig[s:s + W + tmax]
        r = float(np.sqrt(np.mean(fr ** 2)))
        times.append(s / sr)
        rms.append(r)
        if r < rms_gate:
            f0.append(0.0)
            conf.append(0.0)
            continue
        ac = np.fft.irfft(np.fft.rfft(seg, n) * np.conj(np.fft.rfft(fr, n)), n)[:tmax + 1]
        cs = np.cumsum(np.concatenate(([0.0], seg.astype(np.float64) ** 2)))
        d = float(np.sum(fr ** 2)) + (cs[W:W + tmax + 1] - cs[0:tmax + 1]) - 2 * ac
        d[0] = 0.0
        run = np.cumsum(d[1:])
        idx = np.arange(1, tmax + 1)
        cmnd = np.ones(tmax + 1)
        nz = run > 0
        cmnd[1:][nz] = d[1:][nz] * idx[nz] / run[nz]
        cand = np.where(cmnd[tmin:tmax] < thr)[0]
        if len(cand):
            t = cand[0] + tmin
            while t + 1 < tmax and cmnd[t + 1] < cmnd[t]:
                t += 1
        else:
            t = int(np.argmin(cmnd[tmin:tmax])) + tmin
            if cmnd[t] > 0.55:
                f0.append(0.0)
                conf.append(0.0)
                continue
        tf = float(t)
        if 1 <= t < tmax:
            a, b, c = cmnd[t - 1], cmnd[t], cmnd[t + 1]
            den = a - 2 * b + c
            if abs(den) > 1e-12:
                tf = t + float(np.clip(0.5 * (a - c) / den, -1, 1))
        tf = float(np.clip(tf, tmin, tmax - 1))
        f0.append(sr / tf)
        conf.append(float(1 - cmnd[int(round(tf))]))
    return np.array(times), np.array(f0), np.array(conf), np.array(rms)


def _running_median(a, w):
    out = np.full(len(a), np.nan)
    for i in range(len(a)):
        seg = a[max(0, i - w):i + w + 1]
        seg = seg[~np.isnan(seg)]
        if len(seg) >= 3:
            out[i] = np.median(seg)
    return out


def repair_octaves(midi, w=25, passes=3, outlier=7.0):
    """Corrige saltos de +-12/24 semitonos del detector y purga restos."""
    m = midi.copy()
    for _ in range(passes):
        ref = _running_median(m, w)
        ok = (~np.isnan(m)) & (~np.isnan(ref))
        for i in np.where(ok)[0]:
            best, bd = m[i], abs(m[i] - ref[i])
            for k in (-24, -12, 12, 24):
                if abs(m[i] + k - ref[i]) < bd - 1.0:
                    bd, best = abs(m[i] + k - ref[i]), m[i] + k
            m[i] = best
    ref = _running_median(m, w)
    bad = (~np.isnan(m)) & (~np.isnan(ref)) & (np.abs(m - ref) > outlier)
    m[bad] = np.nan
    return m


def track(x, sr, hop=0.005):
    """Devuelve el diccionario de analisis de pitch listo para usar."""
    t, f, c, r = yin(x, sr, hop=hop)
    m = np.where(f > 0, hz2midi(np.where(f > 0, f, 440.0)), np.nan)
    m = repair_octaves(m)
    return dict(t=t, midi=m, conf=c, rms=r, hop=hop, sr=sr)


# -------------------------------------------------------- notas sostenidas
def segment_notes(tr, min_dur=0.055, max_step=0.9):
    """Parte el contorno en eventos de nota (corta en silencios y saltos)."""
    m, t, r = tr['midi'], tr['t'], tr['rms']
    notes, cur = [], []
    for i in range(len(m)):
        if np.isnan(m[i]):
            if cur:
                notes.append(cur)
                cur = []
            continue
        if cur and abs(m[i] - np.median(m[cur[-min(6, len(cur)):]])) > max_step:
            notes.append(cur)
            cur = []
        cur.append(i)
    if cur:
        notes.append(cur)
    out = []
    for idx in notes:
        dur = (idx[-1] - idx[0] + 1) * tr['hop']
        if dur < min_dur:
            continue
        seg = m[idx]
        out.append(dict(i0=idx[0], i1=idx[-1], t0=t[idx[0]], t1=t[idx[-1]] + tr['hop'],
                        dur=dur, pitch=float(np.median(seg)),
                        stability=float(np.std(seg)), energy=float(np.mean(r[idx]))))
    return out


def key_from_notes(notes):
    """Elige tonica y escala ponderando cada nota por duracion x energia."""
    h = np.zeros(12)
    for n in notes:
        h[int(round(n['pitch'])) % 12] += n['dur'] * n['energy']
    if h.sum() <= 0:
        return 0, [0, 2, 3, 5, 7, 8, 10], h
    h = h / h.sum()
    scales = {'menor natural': [0, 2, 3, 5, 7, 8, 10], 'mayor': [0, 2, 4, 5, 7, 9, 11],
              'dorico': [0, 2, 3, 5, 7, 9, 10], 'mixolidio': [0, 2, 4, 5, 7, 9, 10],
              'menor armonica': [0, 2, 3, 5, 7, 8, 11]}
    best = (-1, 0, scales['menor natural'], 'menor natural')
    for k in range(12):
        for nm, iv in scales.items():
            mask = np.zeros(12)
            for i in iv:
                mask[(k + i) % 12] = 1
            # premia cobertura y que la tonica pese
            sc = float((h * mask).sum()) + 0.25 * h[k] + 0.15 * h[(k + 7) % 12]
            if sc > best[0]:
                best = (sc, k, iv, nm)
    return best[1], best[2], h


# ---------------------------------------------------------- onsets / tempo
def onset_envelope(x, sr, hop=0.005):
    """Flujo espectral con semi-rectificacion sobre bandas log."""
    H, W = int(hop * sr), 2048
    win = np.hanning(W)
    frames = range(0, max(1, len(x) - W), H)
    S = np.array([np.abs(np.fft.rfft(x[s:s + W] * win)) for s in frames])
    S = np.log1p(200 * S)
    d = np.diff(S, axis=0, prepend=S[:1])
    flux = np.maximum(d, 0).sum(axis=1)
    flux = flux - core.lowpass(flux, 1.2, 1.0 / hop, order=2)
    flux = np.maximum(flux, 0)
    return np.arange(len(flux)) * hop, flux / (flux.max() + 1e-9)


def estimate_tempo(t_env, env, bpm_min=64, bpm_max=132):
    """Autocorrelacion del flujo con ponderacion log-normal alrededor de 96 BPM."""
    hop = t_env[1] - t_env[0]
    e = env - env.mean()
    ac = np.correlate(e, e, 'full')[len(e) - 1:]
    ac /= (ac[0] + 1e-9)
    lags = np.arange(len(ac)) * hop
    lo, hi = 60.0 / bpm_max, 60.0 / bpm_min
    sel = (lags >= lo) & (lags <= hi)
    if not sel.any():
        return 90.0, 0.0
    w = np.exp(-0.5 * (np.log(np.maximum(lags[sel], 1e-6) / (60.0 / 96.0)) / 0.55) ** 2)
    score = ac[sel] * w
    lag = lags[sel][int(np.argmax(score))]
    return 60.0 / lag, float(np.max(score))


def best_phase(t_env, env, bpm, subdiv=2):
    """Busca el offset de rejilla que mas energia de onset captura."""
    period = 60.0 / bpm
    step = period / subdiv
    hop = t_env[1] - t_env[0]
    best, bo = -1.0, 0.0
    for off in np.arange(0, step, hop):
        grid = np.arange(off, t_env[-1], step)
        idx = np.clip((grid / hop).astype(int), 0, len(env) - 1)
        s = float(env[idx].sum()) / max(1, len(grid))
        if s > best:
            best, bo = s, off
    return bo


def fit_grid(notes, t_env, env, bpm_min=60.0, bpm_max=170.0, step=0.1,
             min_dur=0.10, prefer_bpm=100.0, prefer_width=0.6):
    """Tempo y fase por estadistica circular sobre los ataques de nota.

    Para cada tempo candidato, la fase optima es el angulo medio de los
    ataques tomados modulo el periodo, y la fuerza del tempo es la longitud
    de ese vector medio. Es exacto y cuesta O(candidatos x ataques), frente a
    la busqueda por fuerza bruta sobre rejillas completas.
    """
    ons = np.array([n['t0'] for n in notes if n['dur'] >= min_dur])
    if len(ons) < 4:
        return prefer_bpm, 0.0, 0.0
    w = np.array([n['dur'] * n['energy'] for n in notes if n['dur'] >= min_dur])
    w = w / w.sum()
    hop = t_env[1] - t_env[0] if len(t_env) > 1 else 0.005
    best = (-1.0, prefer_bpm, 0.0)
    for bpm in np.arange(bpm_min, bpm_max + step, step):
        per = 60.0 / bpm
        z = np.sum(w * np.exp(1j * 2 * np.pi * (ons % per) / per))
        ph = (np.angle(z) / (2 * np.pi)) * per
        if ph < 0:
            ph += per
        strength = float(np.abs(z))
        # el pulso tambien tiene que caer donde hay energia de ataque
        grid = np.arange(ph, ons[-1] + per, per)
        gi = np.clip((grid / hop).astype(int), 0, len(env) - 1)
        pulse = min(float(env[gi].mean()) / (env.mean() + 1e-9), 3.0) / 3.0
        prior = np.exp(-0.5 * (np.log(bpm / prefer_bpm) / prefer_width) ** 2)
        sc = (strength * 0.6 + pulse * 0.4) * prior
        if sc > best[0]:
            best = (sc, float(bpm), float(ph))
    return best[1], best[2], best[0]
