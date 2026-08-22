#!/usr/bin/env python3
"""Control de calidad de la mezcla: nivel, fase, espectro, afinacion y ritmo."""
import sys
import numpy as np
import soundfile as sf
from scipy import signal
from dsp import analysis as A, core as C


def true_peak_db(st, sr, os_factor=4):
    up = signal.resample_poly(st, os_factor, 1, axis=0)
    return 20 * np.log10(np.max(np.abs(up)) + 1e-12)


def bands(x, sr, edges=(20, 60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000, 24000)):
    N = 1 << 16
    f = np.fft.rfftfreq(N, 1 / sr)
    acc = np.zeros(len(f))
    w = np.hanning(N)
    cnt = 0
    for s in range(0, max(1, len(x) - N), N // 2):
        acc += np.abs(np.fft.rfft(x[s:s + N] * w)) ** 2
        cnt += 1
    acc /= max(cnt, 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        sel = (f >= lo) & (f < hi)
        out.append((lo, hi, 10 * np.log10(acc[sel].sum() + 1e-20)))
    return out


def main(path, src=None, grid=None):
    st, sr = sf.read(path)
    mono = st[:, 0] + st[:, 1]
    print("== %s ==" % path)
    print("  duracion      %.2f s   %d Hz" % (len(st) / sr, sr))
    print("  pico muestra  %+.2f dBFS" % (20 * np.log10(np.max(np.abs(st)) + 1e-12)))
    print("  pico real     %+.2f dBTP" % true_peak_db(st, sr))
    print("  sonoridad     %.1f LUFS (aprox)" % (C.lufs_ish(mono, sr) - 3.0))
    corr = float(np.corrcoef(st[:, 0], st[:, 1])[0, 1])
    ms = 20 * np.log10(np.std(st[:, 0] - st[:, 1]) / (np.std(st[:, 0] + st[:, 1]) + 1e-12) + 1e-12)
    print("  correlacion L/R %.3f   (compatible en mono si > 0)" % corr)
    print("  relacion S/M    %.1f dB" % ms)
    dr = 20 * np.log10(np.max(np.abs(mono)) / (np.sqrt(np.mean(mono ** 2)) + 1e-12))
    print("  factor de cresta %.1f dB" % dr)

    print("  --- balance espectral ---")
    for lo, hi, d in bands(mono, sr):
        print("   %5d-%5d Hz  %6.1f dB %s" % (lo, hi, d, '#' * max(0, int((d + 20) / 3))))

    if src:
        xs, ss = sf.read(src)
        if xs.ndim > 1:
            xs = xs.mean(axis=1)
        print("  --- afinacion: original vs mezcla ---")
        for tag, sig, s2 in (("original", xs, ss), ("mezcla", mono, sr)):
            tr = A.track(sig.astype(np.float64), s2)
            ns = [n for n in A.segment_notes(tr) if n['dur'] >= 0.12]
            p = np.array([n['pitch'] for n in ns])
            d = np.abs(p - np.round(p)) * 100
            print("   %-9s %2d notas, desviacion al semitono: media %.1f c, p90 %.1f c"
                  % (tag, len(ns), d.mean(), np.percentile(d, 90)))

    if grid:
        env = np.abs(C.highpass(mono, 1200.0, sr, order=4))
        env = C.lowpass(env, 60.0, sr, order=2)
        print("  --- palmas sobre la rejilla ---")
        hits = 0
        for t in grid:
            i = int(t * sr)
            w = env[max(0, i - 600):i + 1800]
            loc = env[max(0, i - 4800):i + 4800]
            if len(w) and w.max() > 1.6 * (np.median(loc) + 1e-9):
                hits += 1
        print("   %d/%d golpes detectados en la rejilla (cada %.3f s)"
              % (hits, len(grid), grid[1] - grid[0] if len(grid) > 1 else 0))


if __name__ == '__main__':
    import json
    g = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, g)
