#!/usr/bin/env python3
"""Mastering: toma una premezcla con margen y entrega los masters finales.

Uso:  python3 master.py out2/premaster.wav out2/master
"""
import argparse
import os
import subprocess

import numpy as np
import soundfile as sf
from scipy import signal

from dsp import core as C, loudness as L, mastering as M

# Curva objetivo de reparto de energia, en dB relativos a la banda 315-630 Hz.
# Es el contorno tipico de un master moderno de voz: cuerpo en los graves
# medios y caida progresiva hacia los agudos.
TARGET = [(40, 80, -6.0), (80, 160, -1.5), (160, 315, 0.5), (315, 630, 0.0),
          (630, 1250, -2.0), (1250, 2500, -4.5), (2500, 5000, -7.0),
          (5000, 8000, -10.5)]


def band_levels(x, sr, edges):
    N = 1 << 15
    win = np.hanning(N)
    acc = np.zeros(N // 2 + 1)
    c = 0
    for s in range(0, max(1, len(x) - N), N // 2):
        acc += np.abs(np.fft.rfft(x[s:s + N] * win)) ** 2
        c += 1
    acc /= max(c, 1)
    f = np.fft.rfftfreq(N, 1.0 / sr)
    out = []
    for lo, hi, *_ in edges:
        sel = (f >= lo) & (f < hi)
        out.append(10 * np.log10(acc[sel].sum() + 1e-20))
    return np.array(out)


def tonal_correction(st, sr, amount=0.55, cap=2.5, verbose=True):
    """EQ ancha que acerca el reparto de energia a la curva objetivo."""
    mono = st[:, 0] + st[:, 1]
    lv = band_levels(mono, sr, TARGET)
    ref_i = 3                                   # banda 315-630 Hz como referencia
    rel = lv - lv[ref_i]
    tgt = np.array([t[2] for t in TARGET])
    corr = np.clip((tgt - rel) * amount, -cap, cap)
    y = st.copy()
    for i, (lo, hi, want) in enumerate(TARGET):
        g = float(corr[i])
        if verbose:
            print("   %5d-%5d Hz  medido %+5.1f  objetivo %+5.1f  aplico %+4.1f dB"
                  % (lo, hi, rel[i], want, g))
        if abs(g) < 0.15:
            continue
        f0 = float(np.sqrt(lo * hi))
        q = 1.0 / max(np.log2(hi / lo), 0.3)
        for c in range(2):
            y[:, c] = C.peaking(y[:, c], f0, g, float(q), sr)
    return y


def chain(pre, sr, verbose=True):
    """Cadena completa, en el orden en que se hace en un estudio."""
    say = print if verbose else (lambda *a, **k: None)
    y = np.stack([M.dc_block(pre[:, c], sr) for c in range(2)], axis=1)

    res = M.find_resonances(y[:, 0] + y[:, 1], sr, n=4, min_excess_db=3.0)
    if res:
        say("2. resonancias corregidas: " +
            ", ".join("%.0f Hz (+%.1f dB)" % r for r in res))
        y = M.tame_resonances(y, sr, res)
    else:
        say("2. sin resonancias que corregir")

    y = M.mono_bass(y, sr, freq=110.0)
    say("3. graves al centro por debajo de 110 Hz")

    say("4. correccion tonal hacia la curva objetivo:")
    y = tonal_correction(y, sr, verbose=verbose)

    y = M.multiband(y, sr)
    say("5. compresion multibanda en 4 bandas (120 / 750 / 4500 Hz)")

    y = M.band_width(y, sr, low_w=0.80, mid_w=1.05, high_w=1.30)
    say("6. ancho por bandas: graves 0.80x, medios 1.05x, agudos 1.30x")

    y = M.tape(y, drive=1.25, mix=0.35)
    say("7. saturacion de cinta (35 % de mezcla)")

    y = np.stack([C.compress(y[:, c], sr, -20.0, 1.5, 40.0, 260.0) for c in range(2)], axis=1)
    say("8. compresion de pegamento 1.5:1")

    y = np.stack([C.shelf(y[:, c], 11000.0, 1.2, sr, 'high') for c in range(2)], axis=1)
    y = np.stack([C.lowpass(y[:, c], 19000.0, sr, order=4) for c in range(2)], axis=1)
    return y


def deliver(y, sr, outdir, targets, verbose=True):
    say = print if verbose else (lambda *a, **k: None)
    os.makedirs(outdir, exist_ok=True)
    made = []
    for name, lufs, ceil in targets:
        m, g = M.hit_target(y, sr, lufs, ceil)
        p = os.path.join(outdir, '%s.wav' % name)
        sf.write(p, m, sr, subtype='PCM_24')
        r = L.report(m, sr)
        say("   %-26s %6.2f LUFS | %5.2f dBTP | LRA %4.1f LU | PLR %4.1f dB"
            % (name, r['lufs'], r['tp'], r['lra'], r['plr']))
        made.append((name, p, m, g))
    return made


def to_cd(y_master, sr, path, lufs, ceil):
    """Version 44.1 kHz / 16 bits con dither conformado."""
    y = signal.resample_poly(y_master, 441, int(sr / 100), axis=0)
    y = M.tp_limiter(y, 44100, ceil)
    y = M.dither(y, bits=16, shaped=True)
    sf.write(path, y, 44100, subtype='PCM_16')
    return L.report(y, 44100)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('premaster')
    ap.add_argument('outdir', nargs='?', default='out2/master')
    ap.add_argument('--ceiling', type=float, default=-1.0)
    a = ap.parse_args()

    pre, sr = sf.read(a.premaster)
    if pre.ndim == 1:
        pre = np.stack([pre] * 2, axis=1)
    r0 = L.report(pre, sr)
    print("== premezcla: %s ==" % a.premaster)
    print("   %.2f s | %.2f LUFS | %.2f dBTP | LRA %.1f LU | PLR %.1f dB"
          % (len(pre) / sr, r0['lufs'], r0['tp'], r0['lra'], r0['plr']))
    print("\n1. bloqueo de continua")
    y = chain(pre, sr)

    print("\n9. entrega:")
    targets = [('master_streaming_-14LUFS', -14.0, a.ceiling),
               ('master_alto_-9.5LUFS', -9.5, a.ceiling),
               ('master_club_-7LUFS', -7.0, a.ceiling)]
    made = deliver(y, sr, a.outdir, targets)

    stream = [m for n, p, m, g in made if 'streaming' in n][0]
    cd = os.path.join(a.outdir, 'master_cd_44k_16bit.wav')
    rc = to_cd(stream, sr, cd, -14.0, a.ceiling)
    print("   %-26s %6.2f LUFS | %5.2f dBTP | 44.1 kHz / 16 bits con dither"
          % ('master_cd_44k_16bit', rc['lufs'], rc['tp']))

    for name, p, m, g in made:
        subprocess.run(['ffmpeg', '-y', '-i', p, '-codec:a', 'libmp3lame', '-b:a', '320k',
                        os.path.splitext(p)[0] + '.mp3', '-loglevel', 'error'], check=False)
    print("\n== masters en %s/ ==" % a.outdir)


if __name__ == '__main__':
    main()
