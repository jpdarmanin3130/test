#!/usr/bin/env python3
"""Produccion completa de la voz: afinacion, coro gospel, palmas y mezcla.

Uso:  python3 render.py <entrada> [salida.wav]
"""
import os
import subprocess
import sys

import numpy as np
import soundfile as sf

from dsp import analysis as A, choir as CH, claps as CL, core as C, psola as P, reverb as R

SR = 48000


def load(path, sr=SR):
    """Decodifica cualquier formato a mono float a la tasa de trabajo."""
    tmp = os.path.join('work', '_in.wav')
    os.makedirs('work', exist_ok=True)
    subprocess.run(['ffmpeg', '-y', '-i', path, '-ar', str(sr), '-ac', '1',
                    '-c:a', 'pcm_f32le', tmp, '-loglevel', 'error'], check=True)
    x, got = sf.read(tmp)
    return x.astype(np.float64), got


def denoise(x, sr, noise_win, reduction_db=10.0):
    """Resta espectral suave usando un tramo de silencio como perfil de ruido."""
    N, H = 2048, 512
    win = np.hanning(N)
    i0, i1 = int(noise_win[0] * sr), int(noise_win[1] * sr)
    prof = []
    for s in range(i0, max(i0 + 1, i1 - N), H):
        prof.append(np.abs(np.fft.rfft(x[s:s + N] * win)))
    if not prof:
        return x
    nz = np.median(np.array(prof), axis=0)
    g_floor = C.db(-reduction_db)
    out = np.zeros(len(x) + N)
    wsum = np.zeros(len(x) + N)
    for s in range(0, len(x) - N, H):
        S = np.fft.rfft(x[s:s + N] * win)
        mag = np.abs(S)
        g = np.clip((mag - 1.6 * nz) / (mag + 1e-9), g_floor, 1.0)
        g = np.convolve(g, np.ones(5) / 5, mode='same')       # suaviza en frecuencia
        fr = np.fft.irfft(S * g, N) * win
        out[s:s + N] += fr
        wsum[s:s + N] += win ** 2
    out[:len(x)] /= np.maximum(wsum[:len(x)], 1e-6)
    return out[:len(x)]


def pan(x, p):
    """Ley de paneo de potencia constante. p en [-1, 1]."""
    return np.stack([x * np.cos((p + 1) * np.pi / 4), x * np.sin((p + 1) * np.pi / 4)], axis=1)


def widen(st, amount=1.0):
    m = (st[:, 0] + st[:, 1]) * 0.5
    s = (st[:, 0] - st[:, 1]) * 0.5 * amount
    return np.stack([m + s, m - s], axis=1)


def limiter(st, sr, ceiling_db=-1.0, lookahead_ms=2.0, release_ms=90.0, passes=2):
    """Limitador con lookahead: la ganancia baja antes del pico y suelta lento."""
    from scipy.ndimage import maximum_filter1d, minimum_filter1d
    ceil = C.db(ceiling_db)
    la = max(1, int(sr * lookahead_ms / 1000.0))
    y = np.stack([np.concatenate([np.zeros(la), st[:-la, c]]) for c in range(2)], axis=1)
    rel = np.exp(-1.0 / (sr * release_ms / 1000.0))
    for _ in range(passes):
        peak = np.max(np.abs(y), axis=1)
        # mira hacia delante: el pico de la ventana manda sobre la ganancia de ahora
        peak = maximum_filter1d(peak, size=2 * la + 1, mode='nearest')
        g = np.minimum(1.0, ceil / (peak + 1e-12))
        g = minimum_filter1d(g, size=2 * la + 1, mode='nearest')
        # relajacion: recupera despacio, ataca instantaneo
        out = np.empty_like(g)
        e = 1.0
        for i in range(len(g)):
            e = g[i] if g[i] < e else rel * e + (1 - rel) * g[i]
            out[i] = e
        k = np.hanning(2 * la + 1)
        out = np.convolve(out, k / k.sum(), mode='same')
        y = y * out[:, None]
    return np.clip(y, -ceil, ceil)      # red de seguridad absoluta


# ---------------------------------------------------------------- cadenas
def lead_chain(x, sr):
    """Solista: limpieza, EQ de voz, dinamica y brillo."""
    y = C.highpass(x, 85.0, sr, order=4)
    y = C.peaking(y, 300.0, -2.5, 1.0, sr)          # quita el barro
    y = C.peaking(y, 180.0, 1.5, 1.2, sr)           # cuerpo
    y = C.peaking(y, 1100.0, -1.5, 1.4, sr)         # nasalidad
    y = C.peaking(y, 3000.0, 3.2, 0.9, sr)          # presencia / inteligibilidad
    y = C.deess(y, sr, freq=5000.0, thresh_db=-34.0, ratio=4.0, amount=0.9)
    y = C.compress(y, sr, thresh_db=-26.0, ratio=2.0, attack_ms=30.0,
                   release_ms=260.0, makeup_db=3.0)     # nivelador
    y = C.compress(y, sr, thresh_db=-16.0, ratio=4.0, attack_ms=6.0,
                   release_ms=90.0, makeup_db=2.5)      # control de picos
    y = C.saturate(y, drive=1.4, mix=0.35)
    y = C.exciter(y, sr, freq=4200.0, amount=0.22)      # aire por encima del techo de 8 kHz
    y = C.shelf(y, 6000.0, 3.0, sr, 'high')
    return y


def choir_chain(st, sr):
    y = np.stack([C.highpass(st[:, c], 110.0, sr, order=2) for c in range(2)], axis=1)
    y = np.stack([C.peaking(y[:, c], 420.0, -3.0, 1.0, sr) for c in range(2)], axis=1)
    y = np.stack([C.peaking(y[:, c], 2400.0, 1.8, 0.8, sr) for c in range(2)], axis=1)
    y = np.stack([C.compress(y[:, c], sr, thresh_db=-26.0, ratio=2.4,
                             attack_ms=40.0, release_ms=300.0) for c in range(2)], axis=1)
    y = np.stack([C.shelf(y[:, c], 7000.0, 2.0, sr, 'high') for c in range(2)], axis=1)
    return widen(y, 1.45)


def clap_chain(st, sr):
    y = np.stack([C.highpass(st[:, c], 200.0, sr, order=2) for c in range(2)], axis=1)
    y = np.stack([C.peaking(y[:, c], 1400.0, 3.0, 1.1, sr) for c in range(2)], axis=1)
    y = np.stack([C.peaking(y[:, c], 600.0, -2.5, 1.0, sr) for c in range(2)], axis=1)
    y = np.stack([C.shelf(y[:, c], 8000.0, 1.2, sr, 'high') for c in range(2)], axis=1)
    y = np.stack([C.compress(y[:, c], sr, thresh_db=-20.0, ratio=3.0,
                             attack_ms=3.0, release_ms=120.0) for c in range(2)], axis=1)
    return widen(y, 1.25)


# ------------------------------------------------------------------ main
def produce(inp, outp='out/voz_gospel.wav', verbose=True, stems=True):
    x, sr = load(inp)
    n = len(x)
    dur = n / sr
    say = print if verbose else (lambda *a, **k: None)
    say("== fuente: %.2f s, %d Hz, pico %.3f ==" % (dur, sr, np.max(np.abs(x))))

    # --- 1. limpieza y analisis -------------------------------------------
    x = C.highpass(x, 65.0, sr, order=2)
    tr0 = A.track(x, sr)
    quiet = _quietest_window(x, sr, 0.25)
    say("perfil de ruido tomado en %.2f-%.2f s" % quiet)
    x = denoise(x, sr, quiet, reduction_db=9.0)
    x = C.gate_expand(x, sr, thresh_db=-46.0, ratio=1.8)

    tr = A.track(x, sr)
    notes = A.segment_notes(tr)
    root, scale, _ = A.key_from_notes(notes)
    say("notas detectadas: %d | centro tonal aprox: %s" % (len(notes), A.NAMES[root]))

    # --- 2. afinacion ------------------------------------------------------
    tuned, corr = P.retune(x, sr, tr, notes, strength=0.90, vibrato_keep=0.85,
                           drift_keep=0.15, max_corr=1.5)
    off = np.abs(corr[corr != 0]) * 100
    say("afinacion: correccion media %.0f cents, maxima %.0f cents" % (off.mean(), off.max()))

    # --- 3. coro -----------------------------------------------------------
    mask = CH.choir_mask(tr, notes, n, sr, min_dur=0.145, attack_ms=190.0,
                         release_ms=380.0, tail_ms=230.0)
    say("coro activo el %.0f%% del tiempo" % (100 * np.mean(mask > 0.3)))
    choir = CH.build(x, sr, tr, corr, mask, seed=11, verbose=verbose)

    # --- 4. palmas ---------------------------------------------------------
    te, env = A.onset_envelope(x, sr)
    bpm, phase = _fit_grid(notes, te, env)
    say("tempo %.2f BPM, fase %.3f s -> palmas en los tiempos 2 y 4" % (bpm, phase))
    grid = CL.backbeat_grid(bpm, phase, dur)
    claps = CL.render_claps(sr, grid, dur, seed=7)[:n]

    # --- 5. cadenas de canal ----------------------------------------------
    lead = lead_chain(tuned, sr)
    # el coro debe sonar como un bloque que empuja, no como un eco lejano
    choir = choir_chain(choir, sr) * C.db(6.0)
    claps = clap_chain(claps, sr)

    # --- 6. reverbs --------------------------------------------------------
    plate = R.make_ir(sr, rt60=1.25, predelay_ms=24.0, damping=0.6, seed=5, width=0.9)
    hall = R.make_ir(sr, rt60=2.70, predelay_ms=14.0, damping=0.45, seed=21,
                     er_count=20, er_spread_ms=95.0, width=1.15)
    room = R.make_ir(sr, rt60=0.55, predelay_ms=6.0, damping=0.7, seed=33, width=1.0)

    lead_st = pan(lead, 0.0) * C.db(-1.0)
    mix_n = n + int(sr * 3.4)
    mix = np.zeros((mix_n, 2))
    _mix(mix, lead_st)
    _mix(mix, choir)
    _mix(mix, claps * C.db(-4.5))

    _mix(mix, R.send(lead, sr, plate, -14.5, hpf=220, lpf=6800, predelay_ms=8.0))
    _mix(mix, R.send(lead, sr, hall, -21.0, hpf=280, lpf=5200))
    _mix(mix, R.send(choir[:, 0] + choir[:, 1], sr, hall, -12.0, hpf=200, lpf=6400))
    _mix(mix, R.send(claps[:, 0] + claps[:, 1], sr, room, -14.0, hpf=300, lpf=9000))
    _mix(mix, R.send(claps[:, 0] + claps[:, 1], sr, hall, -19.0, hpf=400, lpf=6000))

    # --- 7. master ---------------------------------------------------------
    mix = np.stack([C.highpass(mix[:, c], 40.0, sr, order=2) for c in range(2)], axis=1)
    mix = np.stack([C.peaking(mix[:, c], 250.0, -1.2, 0.9, sr) for c in range(2)], axis=1)
    mix = np.stack([C.shelf(mix[:, c], 9000.0, 1.5, sr, 'high') for c in range(2)], axis=1)
    mix = np.stack([C.lowpass(mix[:, c], 18000.0, sr, order=4) for c in range(2)], axis=1)
    mix = np.stack([C.compress(mix[:, c], sr, thresh_db=-16.0, ratio=1.8,
                               attack_ms=25.0, release_ms=180.0) for c in range(2)], axis=1)
    mix = C.saturate(mix, drive=1.15, mix=0.25)
    master_gain = _gain_for_lufs(mix, sr, -11.5)
    mix = mix * C.db(master_gain)
    mix = limiter(mix, sr, ceiling_db=-1.6)     # deja aire para los picos entre muestras
    mix = np.stack([C.fade(mix[:, c], sr, 8.0, 900.0) for c in range(2)], axis=1)

    os.makedirs(os.path.dirname(outp) or '.', exist_ok=True)
    sf.write(outp, mix, sr, subtype='PCM_24')

    if stems:
        sd = os.path.join(os.path.dirname(outp) or '.', 'stems')
        os.makedirs(sd, exist_ok=True)
        for name, bus in (('01_voz_afinada', lead_st),
                          ('02_coro_gospel', choir),
                          ('03_palmas', claps * C.db(-4.5)),
                          ('04_reverb_solista', R.send(lead, sr, plate, -14.5, 220, 6800, 8.0)),
                          ('05_reverb_coro', R.send(choir[:, 0] + choir[:, 1], sr, hall,
                                                    -12.0, 200, 6400))):
            b = np.zeros((mix_n, 2))
            _mix(b, bus)
            # misma ganancia de master que la mezcla: los stems suman al mismo nivel
            sf.write(os.path.join(sd, name + '.wav'),
                     limiter(b * C.db(master_gain), sr, -1.6), sr, subtype='PCM_24')
        sf.write(os.path.join(sd, '00_original.wav'),
                 np.stack([C.pad_to(x, mix_n)] * 2, axis=1), sr, subtype='PCM_24')
        say("stems escritos en %s/" % sd)

    mp3 = os.path.splitext(outp)[0] + '.mp3'
    subprocess.run(['ffmpeg', '-y', '-i', outp, '-codec:a', 'libmp3lame',
                    '-b:a', '320k', mp3, '-loglevel', 'error'], check=False)
    say("== salida: %s  %.2f s  pico %.2f dBFS  sonoridad %.1f LUFS ==" %
        (outp, len(mix) / sr, 20 * np.log10(np.max(np.abs(mix)) + 1e-9),
         C.lufs_ish(mix[:, 0] + mix[:, 1], sr) - 3.0))
    return outp, dict(bpm=bpm, phase=phase, notes=len(notes), grid=grid)


def _mix(dst, src):
    n = min(len(dst), len(src))
    dst[:n] += src[:n]


def _quietest_window(x, sr, win=0.25):
    b = int(win * sr)
    if len(x) <= b:
        return 0.0, len(x) / sr
    e = np.array([np.mean(x[i:i + b] ** 2) for i in range(0, len(x) - b, b // 2)])
    i = int(np.argmin(e)) * (b // 2)
    return i / sr, (i + b) / sr


def _fit_grid(notes, te, env):
    """Elige BPM y fase maximizando ataques de nota que caen en el pulso."""
    ons = np.array([n['t0'] for n in notes if n['dur'] >= 0.10])
    if len(ons) < 4:
        return 96.0, 0.0
    w = np.array([n['dur'] * n['energy'] for n in notes if n['dur'] >= 0.10])
    w = w / w.max()
    hop = te[1] - te[0]
    best = (-1.0, 96.0, 0.0)
    for bpm in np.arange(120.0, 172.0, 0.25):
        per = 60.0 / bpm
        for ph in np.arange(0.0, per, 0.005):
            gr = np.arange(ph, ons[-1] + per, per)
            if len(gr) < 5:
                continue
            d = np.abs(ons[:, None] - gr[None, :]).min(axis=1)
            hit = float(np.sum(w * np.exp(-0.5 * (d / 0.05) ** 2))) / w.sum()
            gi = np.clip((gr / hop).astype(int), 0, len(env) - 1)
            pulse = min(float(env[gi].mean()) / (env.mean() + 1e-9), 3.0) / 3.0
            sc = hit * 0.65 + pulse * 0.35
            if sc > best[0]:
                best = (sc, bpm, ph)
    return best[1], best[2]


def _gain_for_lufs(st, sr, target):
    cur = C.lufs_ish(st[:, 0] + st[:, 1], sr) - 3.0
    return float(np.clip(target - cur, -24.0, 24.0))


if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else 'work/src48.wav'
    dst = sys.argv[2] if len(sys.argv) > 2 else 'out/voz_gospel.wav'
    produce(src, dst)
