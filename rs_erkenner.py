# -*- coding: utf-8 -*-
"""Rotstift - Erkenner (Versuch): Was ist dieses Objekt? Nur aus der Form, ohne Ebenennamen.

Der Erkenner arbeitet auf einem Dreiecksnetz (Punkte in Millimetern, Dreiecke als Indexe). Damit ist er unabhaengig von
der Quelle: Rhino-Objekt, IFC-Bauteil oder OBJ-Datei aus einem freien Datensatz liefern dieselben Merkmale.

    merkmale(punkte, dreiecke, boden_z)        17 Zahlen je Objekt
    sammeln(doc)                               beschriftete Beispiele aus dem Modell (Beschriftung = Ebenenname)
    pruefen(beispiele)                         ehrliche Pruefung: auf einer Gebaeudehaelfte lernen, auf der anderen testen
    lernen(beispiele) / speichern / laden      Modell in erkenner\\modell.json
    erkennen(doc, objekt)                      [(Klasse, Sicherheit), ...] fuer ein Rhino-Objekt

Verfahren: gewichtete naechste Nachbarn auf normierten Merkmalen (reines numpy, laeuft in Rhino ohne Zusatzpakete).
Stand: Versuch. Gelernt wird bisher nur aus dem Modell, in dem man gerade arbeitet.
"""
import json
import math
import os

import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.path.join(HIER, "erkenner")
NAMEN = ["laenge", "breite", "hoehe", "l_zu_b", "h_zu_l", "h_zu_b", "unterkante", "oberkante", "flaeche", "volumen", "fuellung",
         "anteil_senkrecht", "anteil_waagrecht", "anteil_schraeg", "anteil_achsen", "dreiecke", "geschlossen"]

# Ebenenname (letzter Teil, klein) -> Klasse. Was hier nicht steht, wird nicht gelernt.
KLASSEN = [("wand", "Wand"), ("glas", "Glas"), ("rahmen", "Rahmen"), ("türblatt", "Tür"), ("tür", "Tür"), ("sturz", "Sturz"),
           ("stütze", "Stütze"), ("dachstuhl", "Balken"), ("träger", "Balken"), ("geländer", "Geländer"), ("zaun", "Geländer"),
           ("felder", "Geländer"), ("decke", "Decke/Dach"), ("dach", "Decke/Dach"), ("vordach", "Decke/Dach"),
           ("lager", "Möbel"), ("maschine", "Möbel"), ("möbel", "Möbel"), ("werkbank", "Möbel")]


def klasse_aus_ebene(pfad):
    teile = [t.strip().lower() for t in pfad.split("::")]
    if any(t in ("2d", "beschriftung", "plan", "oberfläche") for t in teile):
        return None
    for wort, kl in KLASSEN:
        if teile[-1].startswith(wort) or teile[-1].endswith(wort):
            return kl
    return None


# ------------------------------------------------------------------------------------------------ Merkmale
def merkmale(punkte, dreiecke, boden_z=0.0):
    """17 Merkmale eines Netzes. Laengen in Metern (Bauteile haben eine absolute Groesse: eine Tuer ist rund 2 m hoch)."""
    P = np.asarray(punkte, dtype=float) / 1000.0
    D = np.asarray(dreiecke, dtype=int)
    if len(P) < 3 or len(D) < 1:
        return None
    # Punkte verschweissen (auf 0,1 mm): Quellen liefern dieselbe Form mal mit geteilten, mal mit doppelten Eckpunkten
    _u, erst, zurueck = np.unique(np.round(P, 4), axis=0, return_index=True, return_inverse=True)
    P = P[erst]; D = np.asarray(zurueck).reshape(-1)[D]
    D = D[(D[:, 0] != D[:, 1]) & (D[:, 1] != D[:, 2]) & (D[:, 0] != D[:, 2])]
    if len(D) < 1:
        return None
    a, b, c = P[D[:, 0]], P[D[:, 1]], P[D[:, 2]]
    n = np.cross(b - a, c - a)
    fl = 0.5 * np.linalg.norm(n, axis=1)
    gesamt = float(fl.sum())
    if gesamt <= 1e-9:
        return None
    ne = n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    # Hauptrichtung im Grundriss: aus den waagrechten Flaechennormalen (Waende), sonst aus der Punktwolke
    xy = P[:, :2] - P[:, :2].mean(axis=0)
    w = 0.0
    seit = np.abs(ne[:, 2]) < 0.3
    if fl[seit].sum() > 0.05 * gesamt:
        ang = np.arctan2(ne[seit, 1], ne[seit, 0])
        w = 0.25 * math.atan2(float((fl[seit] * np.sin(4 * ang)).sum()), float((fl[seit] * np.cos(4 * ang)).sum()))
    elif len(xy) > 2:
        kov = np.cov(xy.T)
        werte, vek = np.linalg.eigh(kov)
        w = math.atan2(vek[1, 1], vek[0, 1])
    co, si = math.cos(-w), math.sin(-w)
    u = xy[:, 0] * co - xy[:, 1] * si
    v = xy[:, 0] * si + xy[:, 1] * co
    lu, lv = float(u.max() - u.min()), float(v.max() - v.min())
    L, B = max(lu, lv), min(lu, lv)
    H = float(P[:, 2].max() - P[:, 2].min())
    eps = 0.005
    L, B, H = max(L, eps), max(B, eps), max(H, eps)
    vol = abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0)
    # geschlossen: jede Kante kommt genau zweimal vor
    k = np.sort(np.concatenate([D[:, [0, 1]], D[:, [1, 2]], D[:, [2, 0]]]), axis=1)
    _e, anz = np.unique(k, axis=0, return_counts=True)
    zu = float((anz == 2).mean())
    senk = float(fl[np.abs(ne[:, 2]) < 0.15].sum() / gesamt)          # senkrechte Flaechen (Normale waagrecht)
    waag = float(fl[np.abs(ne[:, 2]) > 0.95].sum() / gesamt)
    # Anteil der senkrechten Flaechen, die in den Hauptachsen liegen (kantig gegen rund/schief)
    ang = np.arctan2(ne[:, 1], ne[:, 0]) - w
    achs = (np.abs(np.sin(2 * ang)) < 0.1) & (np.abs(ne[:, 2]) < 0.15)
    return [math.log(L), math.log(B), math.log(H), math.log(L / B), math.log(H / L), math.log(H / B),
            float(P[:, 2].min() - boden_z / 1000.0), float(P[:, 2].max() - boden_z / 1000.0),
            math.log(gesamt), math.log(max(vol, 1e-6)), min(1.5, vol / (L * B * H)),
            senk, waag, max(0.0, 1.0 - senk - waag), float(fl[achs].sum() / gesamt), math.log(len(D)), zu]


def netz_merkmale(m, boden_z=0.0):
    """Merkmale eines Rhino-Netzes."""
    P = [(p.X, p.Y, p.Z) for p in m.Vertices]
    D = [(f.A, f.B, f.C) for f in m.Faces]
    return merkmale(P, D, boden_z)


# ------------------------------------------------------------------------------------------------ Beispiele aus dem Modell
def sammeln(doc, boden_z=None):
    """Beschriftete Beispiele: jedes Objekt mit Koerper, dessen Ebene eine bekannte Klasse nennt."""
    import rotstift
    import rs_ifc
    if boden_z is None:
        boden_z = rotstift.konfig(doc).get("boden_z", 0.0)
    out = []
    for o in doc.Objects:
        if o.IsDeleted:
            continue
        pfad = doc.Layers[o.Attributes.LayerIndex].FullPath
        kl = klasse_aus_ebene(pfad)
        if not kl:
            continue
        m = rs_ifc._netz(o)
        if m is None:
            continue
        f = netz_merkmale(m, boden_z)
        if f is None:
            continue
        bb = o.Geometry.GetBoundingBox(True)
        out.append({"id": str(o.Id), "klasse": kl, "ebene": pfad, "ort": [bb.Center.X, bb.Center.Y], "f": f})
    return out


# ------------------------------------------------------------------------------------------------ Lernen
def lernen(beispiele):
    X = np.array([b["f"] for b in beispiele], dtype=float)
    mitte = X.mean(axis=0); streu = X.std(axis=0)
    streu[streu < 1e-6] = 1.0
    return {"mitte": mitte.tolist(), "streu": streu.tolist(), "X": ((X - mitte) / streu).round(4).tolist(),
            "y": [b["klasse"] for b in beispiele], "namen": NAMEN}


def vorhersage(modell, f, k=5):
    """[(Klasse, Sicherheit)] absteigend. Sicherheit = Anteil der gewichteten Nachbarn."""
    X = np.asarray(modell["X"]); y = modell["y"]
    z = (np.asarray(f, dtype=float) - np.asarray(modell["mitte"])) / np.asarray(modell["streu"])
    d = np.sqrt(((X - z) ** 2).sum(axis=1))
    nah = np.argsort(d)[:k]
    st = {}
    for i in nah:
        st[y[i]] = st.get(y[i], 0.0) + 1.0 / (d[i] + 0.05)
    s = sum(st.values())
    return sorted(((kl, g / s) for kl, g in st.items()), key=lambda t: -t[1]), float(d[nah[0]])


def pruefen(beispiele, k=5):
    """Auf einer Haelfte des Gebaeudes lernen, auf der anderen pruefen (beide Richtungen). So sieht der Erkenner die
    Pruef-Objekte nie selbst; gleichartige Bauteile derselben Bauart kennt er aber - das ist die Grenze dieses Versuchs."""
    orte = np.array([b["ort"] for b in beispiele])
    achse = int(np.argmax(orte.max(axis=0) - orte.min(axis=0)))
    grenze = float(np.median(orte[:, achse]))
    seite = orte[:, achse] < grenze
    treffer = 0; n = 0; je = {}; verwechselt = {}
    for lernseite in (True, False):
        lern = [b for b, s in zip(beispiele, seite) if s == lernseite]
        test = [b for b, s in zip(beispiele, seite) if s != lernseite]
        if not lern or not test:
            continue
        m = lernen(lern)
        for b in test:
            (kl, _s), _d = vorhersage(m, b["f"], k)[0][0], 0
            r = je.setdefault(b["klasse"], [0, 0]); r[1] += 1; n += 1
            if kl == b["klasse"]:
                r[0] += 1; treffer += 1
            else:
                verwechselt[(b["klasse"], kl)] = verwechselt.get((b["klasse"], kl), 0) + 1
    haeufig = max(je.values(), key=lambda r: r[1])[1] if je else 0
    return {"n": n, "treffer": treffer, "quote": treffer / n if n else 0.0, "raten": haeufig / n if n else 0.0,
            "je_klasse": {kl: (r[0], r[1]) for kl, r in sorted(je.items())},
            "verwechselt": sorted(((a, b, c) for (a, b), c in verwechselt.items()), key=lambda t: -t[2])[:8]}


# ------------------------------------------------------------------------------------------------ Fremde Daten (IFCNet, OBJ)
LAGE = (6, 7, 15)      # Unterkante, Oberkante: fehlen in Datensaetzen, deren Bauteile einzeln im Ursprung liegen;
                       # Zahl der Dreiecke: haengt vom Vernetzer ab, nicht vom Bauteil
IFCNET = {"IfcWall": "Wand", "IfcDoor": "Tür", "IfcFurniture": "Möbel", "IfcBeam": "Balken", "IfcRailing": "Geländer",
          "IfcSlab": "Decke/Dach", "IfcPlate": "Platte", "IfcStair": "Treppe"}


def ohne_lage(beispiele):
    """Kopie der Beispiele ohne die Lage-Merkmale (fuer den Vergleich ueber Quellen hinweg)."""
    return [dict(b, f=[x for i, x in enumerate(b["f"]) if i not in LAGE]) for b in beispiele]


def obj_lesen(pfad, hoechstens=60000):
    """Punkte und Dreiecke einer OBJ-Datei (Vielecke werden gefaechert)."""
    P = []; D = []
    with open(pfad, encoding="utf-8", errors="replace") as f:
        for z in f:
            if z.startswith("v "):
                t = z.split()
                P.append((float(t[1]), float(t[2]), float(t[3])))
            elif z.startswith("f "):
                ix = [int(t.split("/")[0]) for t in z.split()[1:]]
                ix = [i - 1 if i > 0 else len(P) + i for i in ix]
                for j in range(1, len(ix) - 1):
                    D.append((ix[0], ix[j], ix[j + 1]))
                if len(D) > hoechstens:
                    break
    return P, D


def ifcnet_sammeln(ordner, klassen=None, je_klasse=None):
    """Beispiele aus IFCNetCore (Ordner <Klasse>/<train|test>/*.obj, Meter). Rueckgabe: (lern, test), Klasse = IFC-Name."""
    lern, test = [], []
    for kl in sorted(os.listdir(ordner)):
        if not os.path.isdir(os.path.join(ordner, kl)) or (klassen and kl not in klassen):
            continue
        for teil, ziel in (("train", lern), ("test", test)):
            p = os.path.join(ordner, kl, teil)
            if not os.path.isdir(p):
                continue
            n = 0
            for name in sorted(os.listdir(p)):
                if not name.endswith(".obj") or (je_klasse and n >= je_klasse):
                    continue
                try:
                    P, D = obj_lesen(os.path.join(p, name))
                    P = [(x * 1000.0, y * 1000.0, z * 1000.0) for x, y, z in P]
                    f = merkmale(P, D, 0.0)
                except Exception:
                    f = None
                if f is not None and all(math.isfinite(x) for x in f):
                    ziel.append({"id": name, "klasse": kl, "f": f}); n += 1
    return lern, test


def bewerten(modell, test, k=5):
    """Trefferquote eines Modells auf Testbeispielen, je Klasse und gesamt."""
    je = {}; falsch = {}
    for b in test:
        kl = vorhersage(modell, b["f"], k)[0][0][0]
        r = je.setdefault(b["klasse"], [0, 0]); r[1] += 1
        if kl == b["klasse"]:
            r[0] += 1
        else:
            falsch[(b["klasse"], kl)] = falsch.get((b["klasse"], kl), 0) + 1
    n = sum(r[1] for r in je.values()); t = sum(r[0] for r in je.values())
    return {"n": n, "treffer": t, "quote": t / n if n else 0.0,
            "mittel": sum(r[0] / r[1] for r in je.values()) / len(je) if je else 0.0,
            "je_klasse": {kl: (r[0], r[1]) for kl, r in sorted(je.items())},
            "verwechselt": sorted(((a, b, c) for (a, b), c in falsch.items()), key=lambda x: -x[2])[:10]}


# ------------------------------------------------------------------------------------------------ Im Projekt lernen (Rotstift)
# Rotstift kennt Bauteile an Ebenennamen und IFC-Klassen. Objekte ohne solche Angaben bekommen hier eine Rolle, wenn sie
# Objekten mit Angaben im selben Modell deutlich gleichen. Im Zweifel: keine Rolle ("weiss nicht").
MIN_BEISPIELE = 12
ANDERES = "anderes"


def _merkmale_objekt(o, boden_z, ablage):
    """Merkmale eines Rhino-Objekts, je Objekt und Lage einmal gerechnet."""
    import rs_ifc
    bb = o.Geometry.GetBoundingBox(True)
    marke = (round(bb.Min.X), round(bb.Min.Y), round(bb.Min.Z), round(bb.Max.X), round(bb.Max.Y), round(bb.Max.Z))
    alt = ablage.get(str(o.Id))
    if alt is not None and alt[0] == marke:
        return alt[1]
    f = None
    try:
        m = rs_ifc._netz(o)
        if m is not None:
            f = netz_merkmale(m, boden_z)
            if f is not None and not all(math.isfinite(x) for x in f):
                f = None
    except Exception:
        f = None
    ablage[str(o.Id)] = (marke, f)
    return f


def schwelle(modell, anteil=90.0, hoechstens=1500):
    """Wie weit ein Objekt hoechstens von seinem naechsten Beispiel entfernt sein darf: so weit, wie es die Beispiele
    untereinander sind (ohne sich selbst). Mindestens 0,35, damit viele gleiche Teile die Grenze nicht auf null druecken."""
    X = np.asarray(modell["X"])
    if len(X) > hoechstens:
        X = X[np.linspace(0, len(X) - 1, hoechstens).astype(int)]
    q = (X * X).sum(axis=1)
    d2 = q[:, None] + q[None, :] - 2.0 * X @ X.T
    np.fill_diagonal(d2, np.inf)
    nn = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
    return max(0.35, float(np.percentile(nn, anteil)))


def rollen_erkennen(mit, rest, boden_z=0.0, ablage=None, rollen=("wand", "glas", "moebel"), sicher=0.75):
    """mit: [(Rhino-Objekt, Klasse)] - Klasse ist eine Rolle oder ANDERES. rest: [Rhino-Objekt] ohne Angaben.
    Rueckgabe: {Objekt-Id: (Rolle, Sicherheit)} nur fuer die Objekte, bei denen der Erkenner sich sicher ist."""
    ablage = {} if ablage is None else ablage
    bsp = []
    for o, kl in mit:
        f = _merkmale_objekt(o, boden_z, ablage)
        if f is not None:
            bsp.append({"klasse": kl, "f": f})
    if len(bsp) < MIN_BEISPIELE or not any(b["klasse"] in rollen for b in bsp) or not rest:
        return {}
    m = lernen(bsp)
    grenze = schwelle(m)
    out = {}
    for o in rest:
        f = _merkmale_objekt(o, boden_z, ablage)
        if f is None:
            continue
        r, d = vorhersage(m, f)
        if r and r[0][0] in rollen and r[0][1] >= sicher and d <= grenze:
            out[str(o.Id)] = (r[0][0], round(r[0][1], 2))
    return out


def speichern(modell, name="modell"):
    os.makedirs(ORDNER, exist_ok=True)
    p = os.path.join(ORDNER, name + ".json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(modell, f, ensure_ascii=False)
    return p


def laden(name="modell"):
    p = os.path.join(ORDNER, name + ".json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def erkennen(doc, o, modell=None, boden_z=None):
    """Klasse eines Rhino-Objekts aus seiner Form. Rueckgabe: ([(Klasse, Sicherheit)], Abstand zum naechsten Beispiel)."""
    import rotstift
    import rs_ifc
    modell = modell or laden()
    if modell is None:
        return [], None
    if boden_z is None:
        boden_z = rotstift.konfig(doc).get("boden_z", 0.0)
    m = rs_ifc._netz(o)
    f = netz_merkmale(m, boden_z) if m is not None else None
    if f is None:
        return [], None
    return vorhersage(modell, f)
