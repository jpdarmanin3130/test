"""Armonizador diatonico: elige acordes para la melodia y reparte las voces.

Armonizar por intervalos paralelos fijos es seguro pero suena a maquina. Aqui
cada nota del solista recibe un acorde del tono, y cada parte del coro recibe
la nota del acorde mas cercana a su registro y a lo que acababa de cantar
(conduccion de voces). El resultado se mueve como un coro de verdad.
"""
import numpy as np

NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

# Acordes de cuatro notas sobre el modo menor natural, mas la triada mayor
# sobre la tonica (el "lift" gospel que aparece cuando el solista canta la
# tercera mayor). Los grados estan en semitonos desde la tonica.
FAMILY_MINOR = {
    'i7':      [0, 3, 7, 10],
    'III':     [3, 7, 10, 2],
    'iv7':     [5, 8, 0, 3],
    'v7':      [7, 10, 2, 5],
    'VI':      [8, 0, 3, 7],
    'VII':     [10, 2, 5, 8],
    'I':       [0, 4, 7, 10],     # tonica mayor: el "lift" gospel sobre la 3a mayor
}

# Peso de reposo: cuanto "descansa" cada acorde. Se usa para desempatar.
# Reposo relativo. En esta melodia la frase cierra sobre el III (el relativo
# mayor), asi que III e i7 pesan igual como destinos de reposo.
REST = {'III': 1.0, 'i7': 0.95, 'VI': 0.85, 'iv7': 0.75,
        'VII': 0.55, 'v7': 0.60, 'I': 0.50}


class Key:
    def __init__(self, root_pc, family=None):
        self.root = int(root_pc) % 12
        self.family = family or FAMILY_MINOR

    def chord_pcs(self, name):
        return [(self.root + d) % 12 for d in self.family[name]]

    def label(self, name):
        return chord_name(self, name)


def choose_chords(notes, key, hold=0.55, fatigue=0.9, window=6):
    """Un acorde por nota: debe contener la nota del solista.

    Se puntua por (a) el papel de la nota del solista dentro del acorde,
    (b) notas comunes con el acorde anterior, (c) reposo y (d) fatiga: un
    acorde que acaba de sonar mucho pierde peso, para que la armonia no se
    quede clavada en el mismo sitio toda la cancion.
    """
    out = []
    prev = None
    recent = []
    for n in notes:
        pc = int(round(n['pitch'])) % 12
        cands = []
        for name in key.family:
            pcs = key.chord_pcs(name)
            if pc not in pcs:
                continue
            deg = pcs.index(pc)
            role = [1.0, 0.9, 0.75, 0.45][deg]
            common = len(set(pcs) & set(key.chord_pcs(prev))) / 4.0 if prev else 0.0
            keep = hold if name == prev else 0.0
            tired = fatigue * recent.count(name) / max(len(recent), 1)
            cands.append((role + 0.55 * common + keep + 0.30 * REST[name] - tired, name))
        if not cands:                       # nota ajena al tono: se mantiene
            out.append(prev or 'i7')
            continue
        cands.sort(reverse=True)
        prev = cands[0][1]
        out.append(prev)
        recent.append(prev)
        if len(recent) > window:
            recent.pop(0)
    return out


def voice_parts(notes, chords, key, parts, lead_snap=None, spread=True):
    """Asigna a cada parte una nota del acorde por cada nota del solista.

    parts: lista de (nombre, centro_midi, midi_min, midi_max, grado_preferido)
    Las partes se resuelven de grave a agudo y cada una evita la altura exacta
    que ya tomo otra: un coro reparte el acorde, no canta seis veces la misma
    nota.
    """
    res = {p[0]: [] for p in parts}
    last = {p[0]: p[1] for p in parts}
    order = sorted(parts, key=lambda p: p[1])
    for i, (n, ch) in enumerate(zip(notes, chords)):
        pcs = key.chord_pcs(ch)
        lead = lead_snap[i] if lead_snap is not None else round(n['pitch'])
        taken = []
        for name, home, lo, hi, pref in order:
            best, bs = last[name], -1e9
            for gi, pc in enumerate(pcs):
                for m in range(int(lo), int(hi) + 1):
                    if m % 12 != pc % 12:
                        continue
                    s_ = 0.0
                    s_ -= abs(m - home) * 0.16             # cerca de su registro
                    s_ -= abs(m - last[name]) * 0.30       # conduccion de voces
                    s_ += 1.4 if gi == pref else 0.0       # grado preferido
                    if spread:
                        if m in taken:
                            s_ -= 3.5                      # nada de unisonos exactos
                        if any(abs(m - t) == 12 for t in taken):
                            s_ -= 0.7                      # octavas: solo si toca
                    if abs(m - lead) < 1:
                        s_ -= 2.2                          # no duplicar al solista
                    if m > lead + 26 or m < lead - 26:
                        s_ -= 3.0
                    if s_ > bs:
                        bs, best = s_, m
            res[name].append(best)
            last[name] = best
            taken.append(best)
    return {k: np.array(v, float) for k, v in res.items()}


def interval_curve(notes, targets, lead_curve_midi, n, sr, glide_ms=45.0):
    """Convierte los destinos por nota en un desplazamiento por muestra.

    El intervalo respecto al solista cambia de una nota a otra; se cruza en
    rampa corta para que el coro ligue en vez de saltar.
    """
    out = np.zeros(n)
    seg = []
    for n_i, tgt in zip(notes, targets):
        i0, i1 = int(n_i['t0'] * sr), min(n, int(n_i['t1'] * sr))
        if i1 <= i0:
            continue
        lead_med = np.nanmedian(lead_curve_midi[i0:i1])
        if np.isnan(lead_med):
            continue
        seg.append((i0, i1, float(tgt - lead_med)))
    if not seg:
        return out
    # relleno: cada zona mantiene su intervalo hasta la siguiente
    prev_end, prev_val = 0, seg[0][2]
    for i0, i1, v in seg:
        out[prev_end:i0] = prev_val
        out[i0:i1] = v
        prev_end, prev_val = i1, v
    out[prev_end:] = prev_val
    g = max(3, int(sr * glide_ms / 1000.0)) | 1
    k = np.hanning(g)
    return np.convolve(out, k / k.sum(), mode='same')


def detect_key(notes):
    """Deduce la tonica de la familia menor a partir de las notas cantadas.

    La familia de acordes es la misma para una tonalidad mayor y su relativa
    menor, asi que basta con encontrar la coleccion diatonica y devolver su
    tonica menor.
    """
    h = np.zeros(12)
    for n in notes:
        h[int(round(n['pitch'])) % 12] += n['dur'] * n['energy']
    if h.sum() <= 0:
        return Key(0), 0.0
    h = h / h.sum()
    minor = [0, 2, 3, 5, 7, 8, 10]
    best = (-1.0, 0)
    for k in range(12):
        mask = np.zeros(12)
        for d in minor:
            mask[(k + d) % 12] = 1
        cov = float((h * mask).sum())
        # la tonica menor y su relativa mayor deben tener peso propio
        sc = cov + 0.22 * h[k] + 0.22 * h[(k + 3) % 12] + 0.12 * h[(k + 7) % 12]
        if sc > best[0]:
            best = (sc, k)
    return Key(best[1]), best[0]


# Sufijo real de cada grado dentro de la familia menor.
_SUFFIX = {'i7': 'm7', 'III': 'maj7', 'iv7': 'm7', 'v7': 'm7',
           'VI': 'maj7', 'VII': '', 'I': '7'}


def chord_name(key, degree):
    """Nombre real del acorde, p.ej. 'D' o 'Am7', no el grado romano."""
    root = (key.root + key.family[degree][0]) % 12
    return NAMES[root] + _SUFFIX[degree]
