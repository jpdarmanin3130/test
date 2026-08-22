#!/usr/bin/env python3
"""Produccion vocal completa: afinacion, coro gospel mixto, palmas y mezcla.

Uso:  python3 render.py <entrada> [salida.wav] [--key E] [--bpm 155.8]
"""
import argparse
import os
import subprocess

import numpy as np
import soundfile as sf

from dsp import (analysis as A, choir as CH, claps as CL, core as C,
                 harmony as H, psola as P, reverb as R)

SR = 48000


# ------------------------------------------------------------------ audio
def load(path, sr=SR, workdir='work'):
    os.makedirs(workdir, exist_ok=True)
    tmp = os.path.join(workdir, '_in.wav')
    subprocess.run(['ffmpeg', '-y', '-i', path, '-ar', str(sr), '-ac', '1',
                    '-c:a', 'pcm_f32le', tmp, '-loglevel', 'error'], check=True)
    x, got = sf.read(tmp)
    return x.astype(np.float64), got


def denoise(x, sr, noise_win, reduction_db=10.0):
    """Resta espectral suave con perfil tomado de un tramo sin voz."""
    N, Hh = 2048, 512
    win = np.hanning(N)
    i0, i1 = int(noise_win[0] * sr), int(noise_win[1] * sr)
    prof = [np.abs(np.fft.rfft(x[s:s + N] * win))
            for s in range(i0, max(i0 + 1, i1 - N), Hh)]
    if not prof:
        return x
    nz = np.median(np.array(prof), axis=0)
    floor = C.db(-reduction_db)
    out = np.zeros(len(x) + N)
    wsum = np.zeros(len(x) + N)
    for s in range(0, len(x) - N, Hh):
        S = np.fft.rfft(x[s:s + N] * win)
        mag = np.abs(S)
        g = np.clip((mag - 1.6 * nz) / (mag + 1e-9), floor, 1.0)
        g = np.convolve(g, np.ones(5) / 5, mode='same')
        out[s:s + N] += np.fft.irfft(S * g, N) * win
        wsum[s:s + N] += win ** 2
    out[:len(x)] /= np.maximum(wsum[:len(x)], 1e-6)
    return out[:len(x)]


def pan(x, p):
    return np.stack([x * np.cos((p + 1) * np.pi / 4),
                     x * np.sin((p + 1) * np.pi / 4)], axis=1)


def widen(st, amount=1.0):
    m = (st[:, 0] + st[:, 1]) * 0.5
    s = (st[:, 0] - st[:, 1]) * 0.5 * amount
    return np.stack([m + s, m - s], axis=1)


def limiter(st, sr, ceiling_db=-1.6, lookahead_ms=2.0, release_ms=90.0, passes=2):
    """Limitador con lookahead: baja antes del pico y suelta despacio."""
    from scipy.ndimage import maximum_filter1d, minimum_filter1d
    ceil = C.db(ceiling_db)
    la = max(1, int(sr * lookahead_ms / 1000.0))
    y = np.stack([np.concatenate([np.zeros(la), st[:-la, c]]) for c in range(2)], axis=1)
    rel = np.exp(-1.0 / (sr * release_ms / 1000.0))
    for _ in range(passes):
        peak = maximum_filter1d(np.max(np.abs(y), axis=1), size=2 * la + 1, mode='nearest')
        g = minimum_filter1d(np.minimum(1.0, ceil / (peak + 1e-12)),
                             size=2 * la + 1, mode='nearest')
        # relajacion a tasa de control y despues limite duro con el objetivo
        d = max(1, int(sr * release_ms / 1000.0 / 8))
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
        gg = np.convolve(gg, k / k.sum(), mode='same')
        y = y * gg[:, None]
    return np.clip(y, -ceil, ceil)


# ---------------------------------------------------------------- cadenas
def lead_chain(x, sr):
    y = C.highpass(x, 85.0, sr, order=4)
    y = C.peaking(y, 300.0, -2.5, 1.0, sr)
    y = C.peaking(y, 180.0, 1.5, 1.2, sr)
    y = C.peaking(y, 1100.0, -1.5, 1.4, sr)
    y = C.peaking(y, 3000.0, 3.2, 0.9, sr)
    y = C.deess(y, sr, freq=5000.0, thresh_db=-34.0, ratio=4.0, amount=0.9)
    y = C.compress(y, sr, -26.0, 2.0, 30.0, 260.0, makeup_db=3.0)
    y = C.compress(y, sr, -16.0, 4.0, 6.0, 90.0, makeup_db=2.5)
    y = C.saturate(y, drive=1.4, mix=0.35)
    y = C.exciter(y, sr, freq=4200.0, amount=0.22)
    return C.shelf(y, 6000.0, 3.0, sr, 'high')


def choir_chain(st, sr):
    def per(f, *a):
        return np.stack([f(st[:, c], *a) for c in range(2)], axis=1)
    y = per(lambda v: C.highpass(v, 105.0, sr, order=2))
    y = np.stack([C.peaking(y[:, c], 420.0, -3.0, 1.0, sr) for c in range(2)], axis=1)
    y = np.stack([C.peaking(y[:, c], 2600.0, 2.4, 0.8, sr) for c in range(2)], axis=1)
    y = np.stack([C.compress(y[:, c], sr, -26.0, 2.6, 30.0, 260.0) for c in range(2)], axis=1)
    y = C.saturate(y, drive=1.25, mix=0.30)          # empuje, no limpieza
    y = np.stack([C.shelf(y[:, c], 7200.0, 2.2, sr, 'high') for c in range(2)], axis=1)
    return widen(y, 1.5)


def perc_chain(st, sr, hp=200.0, presence=(1400.0, 3.0)):
    def each(f):
        return np.stack([f(st[:, c], c) for c in range(2)], axis=1)
    y = each(lambda v, c: C.highpass(v, hp, sr, order=2))
    y = np.stack([C.peaking(y[:, c], presence[0], presence[1], 1.1, sr) for c in range(2)], axis=1)
    y = np.stack([C.compress(y[:, c], sr, -20.0, 3.0, 3.0, 120.0) for c in range(2)], axis=1)
    return widen(y, 1.2)


# ------------------------------------------------------------------ main
def produce(inp, outp='out/voz_gospel.wav', key_name=None, bpm=None,
            choir_db=0.0, claps_db=0.0, verbose=True, stems=True, workdir='work'):
    x, sr = load(inp, workdir=workdir)
    n = len(x)
    dur = n / sr
    say = print if verbose else (lambda *a, **k: None)
    say("== fuente: %.2f s | %d Hz | pico %.2f dBFS ==" % (dur, sr, 20 * np.log10(np.max(np.abs(x)) + 1e-12)))

    # --- limpieza -------------------------------------------------------
    x = C.highpass(x, 65.0, sr, order=2)
    quiet = _quietest(x, sr, 0.25)
    say("perfil de ruido: %.2f-%.2f s" % quiet)
    x = denoise(x, sr, quiet, reduction_db=9.0)
    x = C.gate_expand(x, sr, thresh_db=-48.0, ratio=1.8)

    tr = A.track(x, sr)
    notes = A.segment_notes(tr)
    if key_name:
        key = H.Key(H.NAMES.index(key_name))
        conf = float('nan')
    else:
        key, conf = H.detect_key(notes)
    say("notas: %d | tonalidad: %s menor / %s mayor (confianza %.2f)"
        % (len(notes), H.NAMES[key.root], H.NAMES[(key.root + 3) % 12], conf))

    # --- afinacion ------------------------------------------------------
    tuned, corr = P.retune(x, sr, tr, notes, strength=0.90, vibrato_keep=0.85,
                           drift_keep=0.15, max_corr=1.5)
    off = np.abs(corr[corr != 0]) * 100
    say("afinacion: %.0f cents de media, %.0f maximo" % (off.mean(), off.max()))

    # --- ritmo ----------------------------------------------------------
    te, env = A.onset_envelope(x, sr)
    if bpm:
        _, phase, sc = A.fit_grid(notes, te, env, bpm_min=bpm, bpm_max=bpm, step=1.0)
    else:
        bpm, phase, sc = A.fit_grid(notes, te, env)
    say("tempo: %.2f BPM, fase %.3f s (ajuste %.2f)" % (bpm, phase, sc))

    # --- coro -----------------------------------------------------------
    mask = CH.choir_mask(tr, notes, n, sr)
    say("coro activo el %.0f%% del tiempo" % (100 * np.mean(mask > 0.3)))
    choir, chords, targets = CH.build(x, sr, tr, notes, corr, mask, key,
                                      bpm=bpm, phase=phase, verbose=verbose)
    from collections import Counter
    say("   acordes: " + ", ".join("%s x%d" % (H.chord_name(key, c), k)
                                   for c, k in Counter(chords).most_common()))

    # --- percusion ------------------------------------------------------
    claps, stomps = CL.groove(sr, bpm, phase, dur, seed=7)
    claps, stomps = claps[:n], stomps[:n]

    # --- canales --------------------------------------------------------
    lead = lead_chain(tuned, sr)
    choir = choir_chain(choir, sr) * C.db(6.0 + choir_db)
    claps = perc_chain(claps, sr) * C.db(claps_db)
    stomps = perc_chain(stomps, sr, hp=45.0, presence=(90.0, 2.5)) * C.db(claps_db)

    # --- reverbs --------------------------------------------------------
    plate = R.make_ir(sr, rt60=1.10, predelay_ms=26.0, damping=0.6, seed=5, width=0.9)
    hall = R.make_ir(sr, rt60=2.60, predelay_ms=14.0, damping=0.45, seed=21,
                     er_count=20, er_spread_ms=95.0, width=1.15)
    room = R.make_ir(sr, rt60=0.55, predelay_ms=6.0, damping=0.7, seed=33)

    mix_n = n + int(sr * 3.4)
    mix = np.zeros((mix_n, 2))
    lead_st = pan(lead, 0.0) * C.db(-1.0)
    buses = [('voz', lead_st), ('coro', choir),
             ('palmas', claps * C.db(-7.0)), ('pisadas', stomps * C.db(-9.5))]
    sends = [('rev_voz', R.send(lead, sr, plate, -16.0, 220, 6800, 8.0)),
             ('rev_voz_hall', R.send(lead, sr, hall, -23.0, 280, 5200)),
             ('rev_coro', R.send(choir[:, 0] + choir[:, 1], sr, hall, -12.5, 200, 6400)),
             ('rev_palmas', R.send(claps[:, 0] + claps[:, 1], sr, room, -15.0, 300, 9000)),
             ('rev_palmas_hall', R.send(claps[:, 0] + claps[:, 1], sr, hall, -20.0, 400, 6000)),
             ('rev_pisadas', R.send(stomps[:, 0] + stomps[:, 1], sr, room, -20.0, 60, 3000))]
    for _, b in buses + sends:
        _add(mix, b)

    # --- premezcla --------------------------------------------------------
    # Se entrega sin compresion de pegamento, sin saturacion y sin limitar:
    # ese trabajo es del mastering, que necesita dinamica con la que trabajar.
    def m(f):
        return np.stack([f(mix[:, c]) for c in range(2)], axis=1)
    mix = m(lambda v: C.highpass(v, 38.0, sr, order=2))
    mix = m(lambda v: C.fade(v, sr, 8.0, 900.0))
    mix = mix * (C.db(-6.0) / (np.max(np.abs(mix)) + 1e-12))   # -6 dBFS de margen
    pre = os.path.join(os.path.dirname(outp) or '.', 'premaster.wav')
    sf.write(pre, mix, sr, subtype='PCM_24')
    say("premezcla (con margen, sin masterizar): %s" % pre)

    os.makedirs(os.path.dirname(outp) or '.', exist_ok=True)
    # Version de referencia rapida (el master de verdad lo hace master.py)
    ref = limiter(mix * C.db(4.6), sr, ceiling_db=-1.6)
    sf.write(outp, ref, sr, subtype='PCM_24')
    mg = 0.0
    if stems:
        sd = os.path.join(os.path.dirname(outp) or '.', 'stems')
        os.makedirs(sd, exist_ok=True)
        for i, (name, b) in enumerate(buses + sends):
            buf = np.zeros((mix_n, 2))
            _add(buf, b)
            sf.write(os.path.join(sd, '%02d_%s.wav' % (i + 1, name)),
                     limiter(buf * C.db(mg), sr, -1.6), sr, subtype='PCM_24')
        sf.write(os.path.join(sd, '00_original.wav'),
                 np.stack([C.pad_to(x, mix_n)] * 2, axis=1), sr, subtype='PCM_24')
        say("stems: %s/" % sd)
    subprocess.run(['ffmpeg', '-y', '-i', outp, '-codec:a', 'libmp3lame', '-b:a', '320k',
                    os.path.splitext(outp)[0] + '.mp3', '-loglevel', 'error'], check=False)
    say("== mezcla: %s | %.2f s | pico %.2f dBFS ==" %
        (outp, len(ref) / sr, 20 * np.log10(np.max(np.abs(ref)) + 1e-12)))
    return pre, dict(bpm=bpm, phase=phase, key=H.NAMES[key.root], notes=len(notes))


def _add(dst, src):
    k = min(len(dst), len(src))
    dst[:k] += src[:k]


def _quietest(x, sr, win=0.25):
    b = int(win * sr)
    if len(x) <= b:
        return 0.0, len(x) / sr
    e = np.array([np.mean(x[i:i + b] ** 2) for i in range(0, len(x) - b, b // 2)])
    i = int(np.argmin(e)) * (b // 2)
    return i / sr, (i + b) / sr


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('input')
    ap.add_argument('output', nargs='?', default='out/voz_gospel.wav')
    ap.add_argument('--key', default=None, help='tonica menor, p.ej. E')
    ap.add_argument('--bpm', type=float, default=None)
    ap.add_argument('--choir-db', type=float, default=0.0)
    ap.add_argument('--claps-db', type=float, default=0.0)
    ap.add_argument('--workdir', default='work')
    a = ap.parse_args()
    produce(a.input, a.output, key_name=a.key, bpm=a.bpm,
            choir_db=a.choir_db, claps_db=a.claps_db, workdir=a.workdir)
