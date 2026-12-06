# -*- coding: utf-8 -*-
"""Rotstift - Gestenerkennung (reines Python, ohne Rhino).

Eingabe: Striche als Listen von Bildschirmpunkten [(x, y), ...].
Ausgabe: Gesten mit Form
  linie, polylinie, schleife, kritzel, kreuz, pfeil, schrift, punkt
"""
import math


def _d(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def laenge(p):
    return sum(_d(p[i], p[i + 1]) for i in range(len(p) - 1))


def abtasten(p, n):
    """Strich gleichmaessig nach Bogenlaenge auf n Punkte bringen (Mausdaten sind ungleichmaessig dicht)."""
    p = [(float(x), float(y)) for x, y in p]
    if len(p) < 2:
        return p
    L = laenge(p)
    if L < 1e-9:
        return [p[0], p[-1]]
    out = [p[0]]
    schritt = L / (n - 1.0)
    weg = 0.0; ziel = schritt
    for i in range(len(p) - 1):
        a, b = p[i], p[i + 1]
        s = _d(a, b)
        while s > 1e-12 and weg + s >= ziel - 1e-9 and len(out) < n - 1:
            t = (ziel - weg) / s
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            ziel += schritt
        weg += s
    out.append(p[-1])
    return out


def rahmen(p):
    xs = [q[0] for q in p]; ys = [q[1] for q in p]
    return [min(xs), min(ys), max(xs), max(ys)]


def dp(pts, tol):
    """Douglas-Peucker ohne Rekursion."""
    n = len(pts)
    if n < 3:
        return list(pts)
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        x0, y0 = pts[i]; x1, y1 = pts[j]
        L = math.hypot(x1 - x0, y1 - y0)
        dmax, k = -1.0, -1
        for m in range(i + 1, j):
            x, y = pts[m]
            dd = abs((y1 - y0) * x - (x1 - x0) * y + x1 * y0 - y1 * x0) / L if L > 1e-9 else math.hypot(x - x0, y - y0)
            if dd > dmax:
                dmax, k = dd, m
        if dmax > tol and k > 0:
            keep[k] = True
            stack.append((i, k)); stack.append((k, j))
    return [p for p, kp in zip(pts, keep) if kp]


def knick(a, b, c):
    """Richtungsaenderung in b in Grad (0 = geradeaus, 180 = Kehrtwende)."""
    ux, uy = b[0] - a[0], b[1] - a[1]
    vx, vy = c[0] - b[0], c[1] - b[1]
    lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
    if lu < 1e-9 or lv < 1e-9:
        return 0.0
    cs = max(-1.0, min(1.0, (ux * vx + uy * vy) / (lu * lv)))
    return math.degrees(math.acos(cs))


def flaeche(p):
    s = 0.0
    for i in range(len(p)):
        x0, y0 = p[i]; x1, y1 = p[(i + 1) % len(p)]
        s += x0 * y1 - x1 * y0
    return s / 2.0


def innen(pt, poly):
    x, y = pt; drin = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]; x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            if x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                drin = not drin
    return drin


def schnitt(a, b, c, d):
    """Schnitt der Strecken ab und cd: (t, u) oder None."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    n = rx * sy - ry * sx
    if abs(n) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / n
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / n
    return (t, u) if 0 <= t <= 1 and 0 <= u <= 1 else None


def _pfeil(v, L):
    """Pfeil in einem Zug: langer Schaft, an der Spitze kurze Haken."""
    for k in range(1, len(v) - 1):
        schaft = v[:k + 1]
        ls = laenge(schaft)
        if ls < 0.5 * L:
            continue
        if any(knick(v[i - 1], v[i], v[i + 1]) > 105 for i in range(1, k)):
            return None
        if knick(v[k - 1], v[k], v[k + 1]) < 110:
            continue
        rest = v[k:]
        if not (1 <= len(rest) - 1 <= 5):
            continue
        if any(_d(q, v[k]) > 0.6 * ls for q in rest):
            continue
        if laenge(rest) < 0.05 * ls:
            continue
        return k
    return None


def einzel(p):
    L = laenge(p); bb = rahmen(p)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    D = math.hypot(bw, bh)
    r = {"L": L, "D": D, "bbox": bb, "start": p[0], "ende": p[-1], "punkte": p, "scharf": 0, "ecken": [p[0], p[-1]],
         "mitte": ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)}
    if L < 1e-6 or D < 1e-6:
        r["form"] = "punkt"
        return r
    v = dp(p, 0.07 * D)
    kn = [knick(v[i - 1], v[i], v[i + 1]) for i in range(1, len(v) - 1)]
    scharf = sum(1 for k in kn if k > 105)
    # Zickzack: die Drehrichtung wechselt von Ecke zu Ecke (bei einem U oder Rechteck bleibt sie gleich)
    dreh = []
    for i in range(1, len(v) - 1):
        kreuz = (v[i][0] - v[i - 1][0]) * (v[i + 1][1] - v[i][1]) - (v[i][1] - v[i - 1][1]) * (v[i + 1][0] - v[i][0])
        dreh.append(1 if kreuz > 0 else -1)
    wechsel = sum(1 for i in range(len(kn) - 1) if kn[i] > 95 and kn[i + 1] > 95 and dreh[i] != dreh[i + 1])   # > 95: eine Treppe (90 Grad) bleibt Linienzug
    if wechsel >= 3:
        scharf = max(scharf, 3)
    sehne = _d(p[0], p[-1])
    r.update({"ecken": v, "knicke": kn, "scharf": scharf})
    k = _pfeil(v, L)
    if k is not None:
        r.update({"form": "pfeil", "spitze": v[k], "schaft": v[:k + 1]})
    elif scharf >= 3:
        r["form"] = "kritzel"
    elif sehne < 0.25 * L and scharf <= 1 and abs(flaeche(p)) > 0.12 * max(bw * bh, 1e-9):
        r["form"] = "schleife"
    elif sehne > 0.85 * L and len(dp(p, 0.12 * D)) == 2:
        r["form"] = "linie"
    else:
        r["form"] = "polylinie"
    return r


def _abstand_rahmen(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


def _vereint(bbs):
    return [min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs)]


def gruppieren(striche, klein):
    """Striche (Bildschirmpunkte) zu Gesten zusammenfassen. klein = Groesse, unter der ein Strich als Schriftteil gilt."""
    E = [einzel(p) for p in striche]
    frei = set(range(len(E)))
    out = []
    for i in list(frei):
        if E[i]["form"] == "punkt":
            frei.discard(i)

    # 1. Handschrift: mindestens drei kleine Striche dicht beieinander
    kl = [i for i in sorted(frei) if E[i]["D"] < klein]
    eltern = {i: i for i in kl}

    def wurzel(i):
        while eltern[i] != i:
            eltern[i] = eltern[eltern[i]]; i = eltern[i]
        return i
    for a in kl:
        for b in kl:
            if a < b and _abstand_rahmen(E[a]["bbox"], E[b]["bbox"]) < 0.8 * klein:
                eltern[wurzel(a)] = wurzel(b)
    gruppen = {}
    for i in kl:
        gruppen.setdefault(wurzel(i), []).append(i)
    for g in gruppen.values():
        if len(g) >= 3:
            bb = _vereint([E[i]["bbox"] for i in g])
            out.append({"form": "schrift", "idx": g, "bbox": bb})
            frei -= set(g)

    # 2. Kreuz: zwei gerade Striche, die sich in der Mitte schneiden
    lin = [i for i in sorted(frei) if E[i]["form"] == "linie"]
    for a in lin:
        for b in lin:
            if a >= b or a not in frei or b not in frei:
                continue
            s = schnitt(E[a]["start"], E[a]["ende"], E[b]["start"], E[b]["ende"])
            if not s or not (0.2 < s[0] < 0.8 and 0.2 < s[1] < 0.8):
                continue
            if min(E[a]["L"], E[b]["L"]) < 0.4 * max(E[a]["L"], E[b]["L"]):
                continue
            w = knick(E[a]["start"], E[a]["ende"], (E[a]["ende"][0] + E[b]["ende"][0] - E[b]["start"][0],
                                                     E[a]["ende"][1] + E[b]["ende"][1] - E[b]["start"][1]))
            if 14 < w < 166:                    # in der Perspektive ist ein Kreuz oft sehr flach
                out.append({"form": "kreuz", "idx": [a, b], "bbox": _vereint([E[a]["bbox"], E[b]["bbox"]])})
                frei -= {a, b}

    # 3. Pfeil aus Schaft + getrennt gezeichneter Spitze
    for s in sorted(frei):
        if s not in frei or E[s]["form"] not in ("linie", "polylinie") or E[s]["scharf"] != 0:
            continue
        ls = E[s]["L"]
        for spitze, start in ((E[s]["ende"], E[s]["start"]), (E[s]["start"], E[s]["ende"])):
            koepfe = [t for t in frei if t != s and E[t]["D"] < 0.45 * ls and _d(E[t]["mitte"], spitze) < 0.3 * ls
                      and E[t]["form"] in ("linie", "polylinie")]
            haken = any(E[t]["form"] == "polylinie" and max(E[t].get("knicke") or [0]) > 50 for t in koepfe)
            if koepfe and (haken or len(koepfe) >= 2):
                pts = E[s]["punkte"] if spitze == E[s]["ende"] else list(reversed(E[s]["punkte"]))
                out.append({"form": "pfeil", "idx": [s] + koepfe, "schaft_idx": s, "start": start, "spitze": spitze,
                            "schaft": pts, "bbox": _vereint([E[i]["bbox"] for i in [s] + koepfe])})
                frei -= set([s] + koepfe)
                break

    # 4. Rest einzeln
    for i in sorted(frei):
        e = E[i]
        g = {"form": e["form"], "idx": [i], "bbox": e["bbox"], "ecken": e["ecken"]}
        if e["form"] == "pfeil":
            g.update({"schaft_idx": i, "start": e["start"], "spitze": e["spitze"], "schaft": e["schaft"]})
        if e["form"] == "schleife":
            g["poly"] = e["punkte"]
        out.append(g)
    for g in out:
        b = g["bbox"]
        g["mitte"] = ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
    return out
