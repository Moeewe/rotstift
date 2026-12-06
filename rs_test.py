# -*- coding: utf-8 -*-
"""Rotstift - Selbsttest der Grundfunktionen (Befehl RsTest).

Baut abseits des Modells eine Probeszene (zwei Waende, zwei Moebel), zeichnet per Skript jede Geste als
Bildpunkt-Strich (so wie der Stift sie liefert), prueft Deutung, Durchstreichen, Rueckgaengig und das Bauen
mit dem Adapter "direkt" und raeumt wieder auf. Modell, echte Vorschlaege, Verlauf und Kamera bleiben unveraendert.
"""
import math
import os
import shutil

import Rhino
import System
from Rhino.Geometry import BoundingBox, Box, Point3d

import geste
import rotstift

X0, Y0 = -80000.0, -40000.0          # Lage der Probeszene
T = "Rotstift Test"


def _linie(a, b, n=20, w=0.0):
    return [(a[0] + (b[0] - a[0]) * i / (n - 1.0) + w * math.sin(i * 1.7), a[1] + (b[1] - a[1]) * i / (n - 1.0) + w * math.cos(i * 1.1)) for i in range(n)]


def lauf(doc):
    import scriptcontext as sc
    v = next(x for x in doc.Views.GetStandardRhinoViews() if x.ActiveViewport.IsPerspectiveProjection)
    vp = v.ActiveViewport
    st = rotstift._zustand()
    merk = (Point3d(vp.CameraLocation), Point3d(vp.CameraTarget), list(st.get("verlauf", [])), st.get("stapel"), st.get("status"))
    st["verlauf"] = []; st["stapel"] = None
    sc.sticky["rotstift_kfg"] = {"adapter": "direkt", "nur_ebenen": [T], "grasshopper": False, "unterordner": "selbsttest",
                                 "ohne_datei": True, "praefix": "T", "ohne_bild": True, "ki_aus": True}
    rotstift.modell_ablage_loeschen(doc)   # Reste eines abgebrochenen Laufs im Modell
    E = []                                 # (ok, Name, Einzelheit)
    zusatz = []                            # Hinweise, die keine Pruefung sind

    def pruef(ok, name, mehr=""):
        E.append((bool(ok), name, mehr))

    try:
        kfg = rotstift.konfig(doc)
        rotstift._ebenen(doc)
        lw = rotstift._ebene(doc, T + "::Wand", (150, 150, 150)); lm = rotstift._ebene(doc, T + "::Möbel", (150, 100, 60))

        def kiste(x0, y0, x1, y1, h, ebene):
            a = Rhino.DocObjects.ObjectAttributes(); a.LayerIndex = ebene
            return doc.Objects.AddBrep(Box(BoundingBox(Point3d(X0 + x0, Y0 + y0, 0), Point3d(X0 + x1, Y0 + y1, h))).ToBrep(), a)
        kiste(0, 0, 6000, 150, 1800, lw)            # Wand A (vorn)
        kiste(0, 4000, 6000, 4150, 1800, lw)        # Wand B (hinten)
        m1 = kiste(1000, 1500, 2000, 2300, 900, lm)
        kiste(3500, 1500, 4500, 2300, 900, lm)
        vp.SetCameraLocations(Point3d(X0 + 4000, Y0 + 2000, 300), Point3d(X0 + 4000, Y0 - 9000, 11000))
        v.Redraw()
        zustand = {"vp": vp, "blick": rotstift.Blick(vp, doc)}

        def S(x, y, z=0.0):
            q = zustand["blick"].WorldToClient(Point3d(X0 + x, Y0 + y, z)); return (q.X, q.Y)

        def zickzack(punkte):
            d = []
            for i in range(len(punkte) - 1):
                d += _linie(punkte[i], punkte[i + 1], 6)
            return d

        def pfeil(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]; L = math.hypot(dx, dy); ux, uy = dx / L, dy / L
            h1, h2 = 0.22 * L, 0.13 * L
            k1 = (b[0] - h1 * ux + h2 * uy, b[1] - h1 * uy - h2 * ux); k2 = (b[0] - h1 * ux - h2 * uy, b[1] - h1 * uy + h2 * ux)
            return _linie(a, b) + _linie(b, k1, 6) + _linie(k1, b, 6) + _linie(b, k2, 6)

        def offen():
            return [x for x in rotstift.laden(doc)["liste"] if x["status"] == "offen"]

        def fall(name, soll, striche, ohne_modell=False):
            """Striche deuten lassen; soll = erwartete Arten der neu entstandenen Vorschlaege."""
            if ohne_modell:
                sc.sticky["rotstift_kfg"]["nur_ebenen"] = ["gibt es nicht"]
            try:
                vorher = set(x["id"] for x in rotstift.laden(doc)["liste"])
                meld = rotstift.auswerten(doc, striche=[{"px": s, "farbe": "rot"} for s in striche], blick=zustand["blick"])
                neu = [x for x in rotstift.laden(doc)["liste"] if x["id"] not in vorher]
                ist = sorted(x["art"] for x in neu)
                pruef(ist == sorted(soll), name, "soll %s, ist %s | %s" % (soll, ist, "; ".join(meld)))
                return neu
            except Exception as ex:
                import traceback
                pruef(False, name, "Fehler: %s | %s" % (ex, traceback.format_exc()[-300:]))
                return []
            finally:
                sc.sticky["rotstift_kfg"]["nur_ebenen"] = [T]

        bauen = []
        # --- ganzer Raum: Schleife um beide Waende und die Moebel + Pfeil hinaus -> alles gemeinsam verschieben
        rm = fall("Schleife um den ganzen Raum + Pfeil -> Raum verschieben", ["verschieben"],
                  [[S(3000 + 4300 * math.cos(2 * math.pi * i / 60.0), 2075 + 3000 * math.sin(2 * math.pi * i / 60.0)) for i in range(61)],
                   pfeil(S(2800, 3000), S(2800, 7500))])
        if rm:
            rollen_rm = sorted(z["rolle"] for z in rm[0]["ziele"])
            pruef(rollen_rm.count("wand") == 2 and rollen_rm.count("moebel") == 2, "Raum verschieben nimmt Wände und Möbel mit", str(rollen_rm))
            pruef(rm[0]["geo"]["vektor"][1] > 2500, "Raum wandert in Pfeilrichtung", str(rm[0]["geo"]["vektor"]))
        rotstift.verwerfen(doc, [x["id"] for x in rm])
        # --- Gesten in der Perspektive
        bauen += fall("Kritzel auf Wand -> Abbruch", ["abbruch_ganz"],
                      [zickzack([S(1200 + 450 * i, 4000, 1600 if i % 2 else 300) for i in range(9)])])
        bauen += fall("Linie auf Wand in Brüstungshöhe -> Fenster", ["fenster"], [_linie(S(800, 0, 1200), S(2000, 0, 1210), 20, 1.0)])
        bauen += fall("Linie auf Wand am Boden -> Tür", ["tuer"], [_linie(S(3000, 0, 250), S(3900, 0, 260), 20, 1.0)])
        # --- Schild im Modell anklicken: Treffer und Menue
        if bauen and bauen[-1]["art"] == "tuer":
            tid = bauen[-1]["id"]
            v.Redraw()
            v.CaptureToBitmap()            # zeichnet sofort (unter macOS kommt Redraw erst spaeter); legt die Schilder ab
            sch = [s for s in (rotstift._zustand().get("schilder") or {}).get(str(vp.Id), []) if s[4] == tid]
            pruef(bool(sch) and rotstift.schild_bei(vp.Id, sch[0][0], sch[0][1]) == tid if sch else False, "Schild der Tür ist anklickbar")
            texte = [p[0] for p in rotstift.schild_punkte(doc, tid)]
            pruef("Bauen" in texte and "Stattdessen: Fenster" in texte and "Verwerfen" in texte and any(t.startswith("Maße:") for t in texte),
                  "Menü am Schild: Bauen, Fenster statt Tür, Maße, Verwerfen", str(texte))
            rotstift.aktion(doc, "anders_art", (tid, "fenster"))
            pruef(next(x for x in offen() if x["id"] == tid)["art"] == "fenster", "Menüwahl „Stattdessen: Fenster“ stellt um")
            rotstift.rueckgaengig(doc)
            pruef(next(x for x in offen() if x["id"] == tid)["art"] == "tuer", "Rückgängig: wieder Tür")
            rotstift.lernen_vergessen(doc)           # der Wechsel eben soll die Lernprobe weiter unten nicht verfaelschen
            # --- eingebaute KI ohne Netz: Auftrag -> Paket -> (gedachte) Antwort -> gepruefte Vorschau
            import rs_ki
            rotstift.sagen(doc, "die Tür soll ein Fenster sein, daneben eine Wand", [tid])
            aid = [a["id"] for a in rotstift.laden(doc).get("auftraege", []) if a["status"] == "offen"][-1]
            pk = rs_ki.anfrage(doc, aid)
            pruef(pk["vorschlaege"] == [tid] and any(b["rolle"] == "wand" for b in pk["daten"]["bauteile"]),
                  "KI-Paket nennt den Vorschlag und die Wände in der Nähe", "%s / %d Bauteile" % (pk["vorschlaege"], len(pk["daten"]["bauteile"])))
            leer = {"vorschlag": "", "art": "", "punkte": [], "ziele": [], "vektor": [], "text": "", "breite": None, "bruestung": None, "hoehe": None, "dicke": None}
            antw = {"antwort": "Fenster statt Tür, Wand daneben.", "schritte": [
                dict(leer, aktion="umstellen", vorschlag=tid, art="fenster"),
                dict(leer, aktion="wand", punkte=[[X0 + 1000, Y0 + 2600], [X0 + 2500, Y0 + 2600]]),
                dict(leer, aktion="verschieben", ziele=["00000000-0000-0000-0000-000000000000"], vektor=[500, 0]),     # erfundenes Bauteil
                dict(leer, aktion="wand", punkte=[[9e9, 0], [9e9, 5000]]),                                             # weit ausserhalb
                dict(leer, aktion="verwerfen", vorschlag="R999"),                                                      # fremder Vorschlag
            ]}
            km = rs_ki.anwenden(doc, pk, antw)
            jetzt = offen()
            pruef(next(x for x in jetzt if x["id"] == tid)["art"] == "fenster", "KI-Antwort stellt die Tür auf Fenster um")
            kw = [x for x in jetzt if x.get("quelle") == "ki" and x["art"] == "wand_neu"]
            pruef(len(kw) == 1, "KI-Antwort legt genau eine neue Wand als Vorschau an", "%d" % len(kw))
            pruef(any("Nicht übernommen (3)" in z for z in km), "erfundenes Bauteil, fremder Vorschlag und Punkt außerhalb werden abgelehnt", "; ".join(km)[:300])
            pruef(not [a for a in rotstift.laden(doc).get("auftraege", []) if a["id"] == aid and a["status"] == "offen"], "Auftrag ist danach erledigt")
            rotstift.verwerfen(doc, [x["id"] for x in kw])
            rotstift.anders(doc, [tid], "tuer", lernen=False)
            rotstift.lernen_vergessen(doc)
        w = fall("Linie im freien Raum -> neue Wand", ["wand_neu"], [_linie(S(300, 3100), S(5600, 3180), 24, 1.5)])
        bauen += w
        if w:
            p = w[0]["geo"]["punkte"]
            pruef(abs(p[0][1] - p[-1][1]) < 1.0, "neue Wand ist begradigt", "y %s / %s" % (p[0][1], p[-1][1]))
        bauen += fall("Schleife im freien Raum -> Zone", ["zone"],
                      [[S(8000 + 1300 * math.cos(2 * math.pi * i / 40.0), 2000 + 1000 * math.sin(2 * math.pi * i / 40.0)) for i in range(41)]])
        vs = fall("Pfeil vom Möbel weg -> verschieben", ["verschieben"], [pfeil(S(1500, 1900, 900), S(1500, 3300, 0))])
        bauen += vs
        if vs and vs[0]["geo"].get("vektor"):
            vek = vs[0]["geo"]["vektor"]
            pruef(abs(vek[0]) < 400 and 900 < vek[1] < 1900, "Verschiebung zeigt zum Pfeilende", "Vektor %s" % vek)
        gk = fall("großes Kreuz über Möbel und Umgebung -> das Möbel, keine Vorschau dahinter wird verworfen", ["moebel_weg"],
                  [_linie(S(3300, 1300, 900), S(4700, 2500, 900), 11), _linie(S(4700, 1300, 900), S(3300, 2500, 900), 11)])
        rotstift.verwerfen(doc, [x["id"] for x in gk])
        bauen += fall("Kreuz auf Möbel -> Möbel weg", ["moebel_weg"],
                      [_linie(S(3600, 1600, 900), S(4400, 2200, 900), 11), _linie(S(4400, 1600, 900), S(3600, 2200, 900), 11)])
        f = min(1.0, vp.Size.Height / 800.0)    # Schriftgroesse folgt dem Fenster (klein = 6 % der Hoehe)
        h = S(8200, 3600)
        fall("Handschrift -> Notiz", ["notiz"], [_linie((h[0] + k * 16 * f, h[1]), (h[0] + (k * 16 + 8) * f, h[1] + 26 * f), 6) for k in range(4)])
        hw = S(5200, 0, 1500)
        hn = fall("Handschrift auf einer Wand bleibt als Notiz erhalten", ["notiz"],
                  [_linie((hw[0] + k * 16 * f, hw[1]), (hw[0] + (k * 16 + 8) * f, hw[1] + 26 * f), 6) for k in range(4)])
        rotstift.verwerfen(doc, [x["id"] for x in hn])
        alt_stapel = st.get("stapel"); st["stapel"] = None
        rotstift.strich_dazu(doc, vp, _linie(S(100, 2000), S(600, 2000)), "rot")
        rotstift.rueckgaengig(doc)
        pruef(st.get("stapel") is None, "letzten Strich zurückgenommen: kein alter Blick bleibt hängen")
        st["stapel"] = alt_stapel
        bauen += fall("leeres Modell: Linienzug -> neue Wand", ["wand_neu"],
                      [_linie(S(9500, 500), S(12500, 520), 16) + _linie(S(12500, 520), S(12480, 3000), 16)[1:]], ohne_modell=True)
        z = fall("leeres Modell: Schleife -> Zone", ["zone"],
                 [[S(11000 + 1200 * math.cos(2 * math.pi * i / 40.0), 5500 + 900 * math.sin(2 * math.pi * i / 40.0)) for i in range(41)]], ohne_modell=True)
        bauen += z
        if z:
            r = rotstift.anders(doc, [z[0]["id"]])
            pruef("Raum" in " ".join(r), "Deutung wechseln: Zone -> Raum", " ".join(r))
            r = rotstift.rueckgaengig(doc)
            pruef("Zone" in " ".join(r), "Rückgängig nach dem Wechsel: wieder Zone", " ".join(r))

        # --- Waende muessen brauchbar sein: buendig an den Wandflaechen, rechtwinklig, bis zur naechsten Wand verlaengert
        def wand(name, striche, pruefung):
            neu = fall(name, ["wand_neu"], striche)
            if neu and "punkte" in neu[0]["geo"]:
                p = neu[0]["geo"]["punkte"]
                ok, mehr = pruefung([(x - X0, y - Y0) for x, y in p])
                pruef(ok, name + ": Geometrie stimmt", "%s | Punkte %s" % (mehr, [(round(x - X0), round(y - Y0)) for x, y in p]))
            rotstift.verwerfen(doc, [x["id"] for x in neu])
        wand("Wand aus dem Raum zur Rückwand, schief und wackelig gezeichnet",
             [_linie(S(2800, 2500), S(2860, 3800), 26, 2.0)],
             lambda p: (len(p) == 2 and abs(p[0][0] - p[1][0]) < 1 and abs(p[1][1] - 4000) < 2 and abs(p[0][1] - 2500) < 150, "soll senkrecht, Ende y 4000, Anfang frei bei 2500"))
        wand("Wand endet 70 cm vor der Rückwand -> wird bis zur Wand verlängert",
             [_linie(S(5300, 1900), S(5330, 3300), 22, 1.5)],
             lambda p: (len(p) == 2 and abs(p[0][0] - p[1][0]) < 1 and abs(p[1][1] - 4000) < 2, "soll Ende y 4000"))
        wand("Wand über die Rückwand hinaus gezeichnet -> endet an der Wandfläche",
             [_linie(S(2600, 2600), S(2620, 4300), 20, 1.0)],
             lambda p: (len(p) == 2 and abs(p[1][1] - 4000) < 2 and abs(p[0][0] - p[1][0]) < 1, "soll y 4000"))
        wand("L-förmige Wand mit zittriger Ecke -> zwei rechtwinklige Stücke",
             [_linie(S(2700, 3700), S(2720, 2700), 14, 1.0) + _linie(S(2720, 2700), S(2790, 2640), 4) + _linie(S(2790, 2640), S(3350, 2660), 12, 1.0)],
             lambda p: (len(p) == 3 and abs(p[0][0] - p[1][0]) < 1 and abs(p[1][1] - p[2][1]) < 1 and abs(p[0][1] - 4000) < 2
                        and (p[2][0] - p[1][0]) % 50 < 1, "soll 3 Punkte, rechter Winkel, Anfang y 4000, Länge im 5-cm-Raster"))

        # --- Masse, Merken, Rueckfrage
        f1 = fall("Fenster für die Maße", ["fenster"], [_linie(S(4300, 0, 1200), S(5500, 0, 1205), 20, 1.0)])
        if f1:
            a = f1[0]
            pruef(a.get("mass_offen") is True, "neues Fenster ohne gemerkte Maße fragt nach")
            par = rotstift.parameter(doc, a["id"])
            pruef(par and [f["key"] for f in par["felder"]] == ["breite", "bruestung", "hoehe"] and par["ifc"] == "IfcWindow",
                  "Maße-Editor: Breite, Brüstung, Höhe und IFC-Klasse", str(par))
            rotstift.parameter_setzen(doc, a["id"], {"breite": 1.0, "bruestung": 0.6, "hoehe": 1.0}, True)
            g = [x for x in rotstift.laden(doc)["liste"] if x["id"] == a["id"]][0]["geo"]
            br = math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1])
            pruef([round(z) for z in g.get("oz", [])] == [600, 1600] and abs(br - 1000) < 2, "Maße gesetzt: 1,00 breit, Brüstung 0,60, Höhe 1,00", "%s / %s" % (g.get("oz"), br))
            f2 = fall("nächstes Fenster übernimmt die gemerkten Maße", ["fenster"], [_linie(S(2150, 0, 1300), S(2850, 0, 1305), 16, 1.0)])
            if f2:
                g2 = f2[0]["geo"]
                pruef([round(z) for z in g2.get("oz", [])] == [600, 1600] and not f2[0].get("mass_offen"), "gemerkt: gleiche Brüstung und Höhe, keine Rückfrage", str(g2.get("oz")))
                rotstift.parameter_setzen(doc, f2[0]["id"], {"hoehe": 0.8}, False)
                pruef(not (rotstift.konfig(doc).get("merke") or {}).get("fenster"), "Merken aus: Maße wieder frei")
                r = rotstift.rueckgaengig(doc)
                g3 = [x for x in rotstift.laden(doc)["liste"] if x["id"] == f2[0]["id"]][0]["geo"]
                pruef([round(z) for z in g3.get("oz", [])] == [600, 1600], "Rückgängig nimmt die Maßänderung zurück", " ".join(r))
            rotstift.verwerfen(doc, [x["id"] for x in f1 + (f2 or [])])

        # --- Lernen: zweimal Tuer -> Fenster umgestellt, beim dritten Mal kommt gleich das Fenster
        lern = []
        for k, x0 in enumerate((4300, 4750, 5200)):
            n1 = fall("Lernen %d: kurze Linie am Wandfuß" % (k + 1), ["tuer"] if k < 2 else ["fenster"],
                      [_linie(S(x0, 0, 250), S(x0 + 380, 0, 255), 12, 0.6)])
            lern += n1
            if n1 and k < 2:
                rotstift.anders(doc, [n1[0]["id"]], "fenster")
        if len(lern) == 3:
            pruef(lern[2].get("gelernt") is True, "nach zwei Korrekturen wird gleich das Fenster vorgeschlagen (gelernt)")
        rotstift.verwerfen(doc, [x["id"] for x in lern])
        rotstift.lernen_vergessen(doc)

        # --- Modell ohne jede Angabe: Wand und Moebel werden an der Form erkannt
        lroh = rotstift._ebene(doc, "Rotstift Roh::Zeug", (120, 120, 120))
        aroh = Rhino.DocObjects.ObjectAttributes(); aroh.LayerIndex = lroh
        for q0, q1 in (((20000, 0, 0), (25000, 200, 2600)), ((21000, 1500, 0), (22200, 2300, 750)), ((20000, 0, -300), (25000, 4000, -50))):
            doc.Objects.AddBrep(Box(BoundingBox(Point3d(X0 + q0[0], Y0 + q0[1], q0[2]), Point3d(X0 + q1[0], Y0 + q1[1], q1[2]))).ToBrep(), aroh)
        sc.sticky["rotstift_kfg"]["nur_ebenen"] = ["Rotstift Roh"]
        rollen = sorted(z["rolle"] for z in rotstift.ziele(doc, rotstift.konfig(doc)))
        sc.sticky["rotstift_kfg"]["nur_ebenen"] = [T]
        pruef(rollen == ["moebel", "wand"], "Modell ohne Daten: Wand und Möbel an der Form erkannt, Bodenplatte nicht", str(rollen))

        # --- Im Projekt lernen: Objekte auf nichtssagender Ebene bekommen die Rolle gleichartiger Bauteile - oder keine
        try:
            import numpy
            np_da = True
        except ImportError:
            np_da = False
            zusatz.append("Erkenner nicht geprüft: numpy ist nicht installiert")
        if np_da:
            he = Rhino.RhinoDoc.CreateHeadless(None)
            try:
                he.ModelUnitSystem = Rhino.UnitSystem.Millimeters

                def kiste_he(ebene, x, y, z, l, b, h):
                    at = Rhino.DocObjects.ObjectAttributes(); at.LayerIndex = rotstift._ebene(he, ebene, (120, 120, 120))
                    return str(he.Objects.AddBrep(Box(BoundingBox(Point3d(x, y, z), Point3d(x + l, y + b, z + h))).ToBrep(), at))
                for i in range(16):
                    kiste_he("Bau::Wand", i * 6000, 0, 0, 3000 + 150 * i, 150, 2600)
                for i in range(14):
                    kiste_he("Ausstattung::Möbel", i * 3000, 5000, 0, 1200 + 40 * i, 700, 750)
                for i in range(12):
                    kiste_he("Bau::Dachstuhl", i * 1000, 9000, 5000, 120, 6000 + 100 * i, 240)
                e_wand = kiste_he("Ebene 01", 0, 20000, 0, 4100, 150, 2600)
                e_tisch = kiste_he("Ebene 01", 8000, 20000, 0, 1500, 700, 750)
                e_balken = kiste_he("Ebene 01", 12000, 20000, 5000, 120, 6500, 240)
                e_fremd = kiste_he("Ebene 01", 20000, 20000, 0, 9000, 9000, 9000)
                kf = dict(rotstift.STANDARD); kf["grasshopper"] = False
                er = {z["id"]: z for z in rotstift.ziele(he, kf)}
                pruef(er.get(e_wand, {}).get("rolle") == "wand" and er.get(e_tisch, {}).get("rolle") == "moebel",
                      "Erkenner: Wand und Tisch ohne Angaben bekommen ihre Rolle aus gleichartigen Bauteilen",
                      "%s / %s" % (er.get(e_wand, {}).get("rolle"), er.get(e_tisch, {}).get("rolle")))
                pruef(e_balken not in er and e_fremd not in er, "Erkenner: Balken und Unbekanntes bleiben ohne Rolle (weiß nicht)")
                kf["lernen_form"] = False
                pruef(e_wand not in {z["id"] for z in rotstift.ziele(he, kf)}, "Erkenner lässt sich abschalten (lernen_form)")
            finally:
                he.Dispose()

        # --- IFC: schreiben, pruefen, zuruecklesen (nur wenn ifcopenshell da ist; laeuft in zwei unsichtbaren Dokumenten)
        try:
            import ifcopenshell
            ifc_da = True
        except ImportError:
            ifc_da = False
            zusatz.append("IFC nicht geprüft: ifcopenshell ist nicht installiert")
        if ifc_da:
            import tempfile
            import rs_demo
            import rs_ifc
            alt_kfg = sc.sticky.get("rotstift_kfg")
            h1 = Rhino.RhinoDoc.CreateHeadless(None); h2 = Rhino.RhinoDoc.CreateHeadless(None)
            try:
                sc.sticky["rotstift_kfg"] = {"grasshopper": False, "ohne_datei": True}
                h1.ModelUnitSystem = Rhino.UnitSystem.Millimeters; h2.ModelUnitSystem = Rhino.UnitSystem.Millimeters
                rs_demo.szene(h1, False)
                pf = rotstift.os.path.join(tempfile.gettempdir(), "rotstift_selbsttest.ifc")
                ex = rs_ifc.exportieren(h1, pf)
                pruef(ex["klassen"].get("IfcWall") == 8 and ex["klassen"].get("IfcFurniture") == 7, "IFC-Export: 8 Wände und 7 Möbel geschrieben", str(ex["klassen"]))
                meld = rs_ifc.pruefen(pf)
                pruef(not meld, "IFC-Datei besteht die Schema-Prüfung (IFC 4)", "; ".join(meld[:2]))
                rs_ifc.importieren(h2, pf)
                kf = dict(rotstift.STANDARD); kf["grasshopper"] = False
                zi = rotstift.ziele(h2, kf)
                vol1 = sorted(round(z["geo"].GetVolume() / 1e9, 2) for z in rotstift.ziele(h1, kf) if z["rolle"] == "wand")
                vol2 = sorted(round(z["geo"].GetVolume() / 1e9, 2) for z in zi if z["rolle"] == "wand")
                pruef(sorted(z["rolle"] for z in zi).count("wand") == 8 and vol1 == vol2,
                      "IFC-Import: Wände kommen als Wände zurück, gleiche Körper", "%s / %s" % (vol1, vol2))
            finally:
                h1.Dispose(); h2.Dispose()
                if alt_kfg is None:
                    sc.sticky.Remove("rotstift_kfg")
                else:
                    sc.sticky["rotstift_kfg"] = alt_kfg

        # --- echte Mausdaten sind ungleichmaessig: am Anfang dicht, am Ende duenn
        roh = [S(6500 + 2500 * (i / 60.0) ** 3, 3300) for i in range(61)]
        u = fall("ungleichmäßig dichte Mauspunkte -> trotzdem neue Wand", ["wand_neu"], [roh])
        rotstift.verwerfen(doc, [x["id"] for x in u])
        pruef(len(geste.abtasten(roh, 48)) == 48, "Strich wird auf 48 Punkte gebracht")

        # --- Kamera wird nach dem Zeichnen verstellt: gedeutet wird trotzdem mit dem Blick vom Zeichnen
        sc.sticky["rotstift_kfg"]["ohne_bild"] = False
        strich = _linie(S(4300, 0, 1200), S(5500, 0, 1205), 20, 1.0)
        vp.SetCameraLocations(Point3d(X0 + 4000, Y0 + 2000, 300), Point3d(X0 - 9000, Y0 - 3000, 6000)); v.Redraw()
        gedreht = rotstift._blick_schluessel(vp)
        k = fall("Ansicht nach dem Zeichnen gedreht -> gleiche Deutung (Fenster)", ["fenster"], [strich])
        pruef(rotstift._blick_schluessel(vp) == gedreht, "die gedrehte Ansicht bleibt danach unangetastet")
        import os
        pruef(bool(k) and k[0].get("bild") and os.path.exists(k[0]["bild"]), "Bild für die KI zeigt den Blick vom Zeichnen")
        rotstift.verwerfen(doc, [x["id"] for x in k])
        sc.sticky["rotstift_kfg"]["ohne_bild"] = True
        vp.SetCameraLocations(Point3d(X0 + 4000, Y0 + 2000, 300), Point3d(X0 + 4000, Y0 - 9000, 11000)); v.Redraw()

        # --- Vorschau im Weg: ein Strich auf einer schon markierten Wand meint die Wand, nicht die Vorschau
        q = fall("Strich auf Wand unter einer Vorschau -> Fenster in der Wand", ["fenster"], [_linie(S(4200, 4000, 1200), S(5400, 4000, 1210), 20, 1.0)])
        rotstift.verwerfen(doc, [x["id"] for x in q])

        # --- Durchstreichen einer Vorschau verwirft sie
        d1 = fall("Probe-Wand für das Durchstreichen", ["wand_neu"], [_linie(S(6800, 500), S(6830, 2600), 20, 0.5)])
        if d1:
            p = d1[0]["geo"]["punkte"]; xm = (p[0][0] + p[-1][0]) / 2.0 - X0
            ya, yb = p[0][1] - Y0, p[-1][1] - Y0
            n_vor = len(offen())
            fall("Vorschau durchgestrichen -> verworfen, nichts Neues", [],
                 [zickzack([S(xm, ya + (yb - ya) * (0.15 + 0.7 * i / 8.0), 300 if i % 2 else 1500) for i in range(9)])])
            stand = [x["status"] for x in rotstift.laden(doc)["liste"] if x["id"] == d1[0]["id"]]
            pruef(stand == ["verworfen"] and len(offen()) == n_vor - 1, "die durchgestrichene Vorschau ist weg", str(stand))
            r = rotstift.rueckgaengig(doc)
            stand = [x["status"] for x in rotstift.laden(doc)["liste"] if x["id"] == d1[0]["id"]]
            pruef(stand == ["offen"], "Rückgängig holt die verworfene Vorschau zurück", " ".join(r))
            rotstift.verwerfen(doc, [d1[0]["id"]])

        # --- Stapel und Verlauf (so arbeitet der Stift): zwei Striche, einer zurueck, deuten, Deutung zurueck
        rotstift.strich_dazu(doc, vp, _linie(S(7200, 3300), S(9300, 3330), 20), "rot")
        rotstift.strich_dazu(doc, vp, _linie(S(9600, 500), S(9630, 2500), 20), "blau")
        pruef(rotstift.stapel_offen() == 2, "zwei Striche liegen im Stapel")
        rotstift.rueckgaengig(doc)
        pruef(rotstift.stapel_offen() == 1, "Rückgängig nimmt den letzten Strich weg")
        vorher = set(x["id"] for x in rotstift.laden(doc)["liste"])
        rotstift.stapel_auswerten(doc)
        neu = [x for x in rotstift.laden(doc)["liste"] if x["id"] not in vorher]
        pruef([x["art"] for x in neu] == ["wand_neu"] and rotstift.stapel_offen() == 0, "Stapel gedeutet: eine neue Wand", str([x["art"] for x in neu]))
        rotstift.rueckgaengig(doc)
        pruef(neu and [x["status"] for x in rotstift.laden(doc)["liste"] if x["id"] == neu[0]["id"]] == ["verworfen"],
              "Rückgängig nimmt die Deutung zurück")
        rotstift.strich_dazu(doc, vp, _linie(S(7200, 3300), S(9300, 3330), 20), "rot")
        n_offen = len(offen())
        r = rotstift.alles_loeschen(doc)
        pruef(rotstift.stapel_offen() == 0 and len(offen()) == 0, "Alles löschen: keine Striche, keine Vorschau", " ".join(r))
        rotstift.rueckgaengig(doc)
        pruef(len(offen()) == n_offen, "Rückgängig nach Alles löschen holt die Vorschauen zurück", "%d statt %d" % (len(offen()), n_offen))

        # --- dieselben Grundgesten im Grundriss (Parallelansicht von oben)
        oben = next((x for x in doc.Views.GetStandardRhinoViews() if not x.ActiveViewport.IsPerspectiveProjection
                     and abs(x.ActiveViewport.CameraDirection.Z) > 0.99 * x.ActiveViewport.CameraDirection.Length), None)
        if oben is None:
            pruef(False, "Grundriss-Ansicht vorhanden", "keine Parallelansicht von oben gefunden")
        else:
            vp2 = oben.ActiveViewport
            vp2.PushViewProjection()
            try:
                vp2.ZoomBoundingBox(BoundingBox(Point3d(X0 - 1000, Y0 - 1000, 0), Point3d(X0 + 10000, Y0 + 6000, 2000)))
                oben.Redraw()
                zustand["blick"] = rotstift.Blick(vp2, doc)
                g = []
                g += fall("Grundriss: Linie entlang der Wand -> Tür", ["tuer"], [_linie(S(2500, 4075), S(3400, 4080), 16, 0.5)])
                g += fall("Grundriss: lange Linie entlang der Wand -> Fenster", ["fenster"], [_linie(S(600, 75), S(2700, 80), 20, 0.5)])
                g += fall("Grundriss: kurzer Strich quer durch die Wand -> Tür", ["tuer"], [_linie(S(5000, 3650), S(5010, 4500), 14)])
                g += fall("Grundriss: Kritzel über der Wand -> Abbruch", ["abbruch"],
                          [zickzack([S(3300 + 250 * i, 75 + (220 if i % 2 else -220)) for i in range(9)])])
                g += fall("Grundriss: Linie im Raum -> neue Wand", ["wand_neu"], [_linie(S(5200, 300), S(5230, 3600), 20, 0.5)])
                rotstift.verwerfen(doc, [x["id"] for x in g])
                wand("Grundriss: Wand von Wand zu Wand, schief gezeichnet -> bündig und rechtwinklig",
                     [_linie(S(2800, 320), S(2890, 3850), 26, 0.6)],
                     lambda p: (len(p) == 2 and abs(p[0][0] - p[1][0]) < 1 and abs(p[0][1] - 150) < 2 and abs(p[1][1] - 4000) < 2, "soll x gleich, y 150 und 4000"))
                wand("Grundriss: Wand auf der Wand begonnen und über die andere hinaus -> endet an beiden Flächen",
                     [_linie(S(5300, 60), S(5320, 4250), 26, 0.6)],
                     lambda p: (len(p) == 2 and abs(p[0][1] - 150) < 2 and abs(p[1][1] - 4000) < 2, "soll y 150 und 4000"))
                wand("Grundriss: U-förmiger Raumteiler mit Zittern -> drei rechtwinklige Stücke",
                     [_linie(S(2600, 3900), S(2620, 3000), 10, 0.6) + _linie(S(2620, 3000), S(3300, 2980), 10, 0.6)[1:] + _linie(S(3300, 2980), S(3320, 3900), 10, 0.6)[1:]],
                     lambda p: (len(p) == 4 and abs(p[0][1] - 4000) < 2 and abs(p[3][1] - 4000) < 2 and abs(p[0][0] - p[1][0]) < 1
                                and abs(p[1][1] - p[2][1]) < 1 and abs(p[2][0] - p[3][0]) < 1, "soll 4 Punkte, U an der Rückwand"))
            finally:
                vp2.PopViewProjection()
                oben.Redraw()
                zustand["blick"] = rotstift.Blick(vp, doc)

        # --- bauen (direkt): alles Vorgemerkte muss durchgehen
        def szenenbild():
            out = []
            for o in rotstift._auf(doc, T):
                bb = o.Geometry.GetBoundingBox(True)
                out.append((rotstift._pfad(doc, o), round(bb.Min.X), round(bb.Min.Y), round(bb.Max.X), round(bb.Max.Y), round(bb.Max.Z),
                            o.Attributes.GetUserString("Status") or "", o.Attributes.GetUserString("IfcClass") or ""))
            return sorted(out)

        d = rotstift.laden(doc)
        ids = [x["id"] for x in d["liste"] if x["status"] == "offen" and x["id"] in [b["id"] for b in bauen]]
        # --- Bauen und wieder zuruecknehmen: das Modell muss danach genau wie vorher sein, die Vorschlaege wieder offen
        vorher_bild = szenenbild()
        rotstift.annehmen(doc, ids)
        pruef(szenenbild() != vorher_bild, "Bauen ändert das Modell")
        zm = rotstift.zurueck(doc, list(ids))
        nachher_bild = szenenbild()
        pruef(nachher_bild == vorher_bild, "Zurücknehmen: Modell genau wie vor dem Bauen",
              "%d statt %d Objekte | %s" % (len(nachher_bild), len(vorher_bild), "; ".join(zm)[:300]))
        reste = [o for pf in ("Rotstift::",) for o in rotstift._auf(doc, pf) if o.Geometry.GetBoundingBox(True).Max.X < X0 + 40000]
        pruef(not reste, "Zurücknehmen lässt nichts auf den Rotstift-Ebenen zurück", "%d Objekte" % len(reste))
        pruef(all(x["status"] == "offen" for x in rotstift.laden(doc)["liste"] if x["id"] in ids), "zurückgenommene Vorschläge sind wieder offen")
        meld = rotstift.annehmen(doc, ids)
        schlecht = [zz for zz in meld if "nicht gebaut" in zz]
        pruef(not schlecht and len(ids) == len(bauen), "Bauen: %d Vorschläge" % len(ids), "; ".join(schlecht) or "%d von %d offen" % (len(ids), len(bauen)))
        o = doc.Objects.FindId(m1)
        pruef(o is not None and o.Geometry.GetBoundingBox(True).Center.Y - Y0 > 2500, "Möbel steht nach dem Bauen am neuen Ort")
        rest = rotstift._auf(doc, T + "::Wand")
        pruef(len(rest) >= 1 and len(rotstift._auf(doc, "Rotstift::Abbruch")) >= 3, "Wand geschnitten, Abbruch liegt gelb daneben",
              "%d Wandteile, %d Abbruchteile" % (len(rest), len(rotstift._auf(doc, "Rotstift::Abbruch"))))

        # --- Neu: Wand hoeher/niedriger (Pfeil senkrecht), Kurven-Stift (schwarz), Blick zurueck, Aenderungsliste
        try:
            vorne = kiste(500, -2600, 5500, -2450, 1800, lw)
            linse0 = vp.Camera35mmLensLength
            vp.Camera35mmLensLength = 24.0
            vp.SetCameraLocations(Point3d(X0 + 3000, Y0 - 2000, 800), Point3d(X0 + 3000, Y0 - 9500, 5000))
            v.Redraw()
            zustand["blick"] = rotstift.Blick(vp, doc)

            def gebaut_auf(ebene, rid):
                return [o for o in rotstift._auf(doc, ebene) if o.Attributes.GetUserString("rs.bau") == rid]

            hoch = fall("Pfeil auf der Wand nach oben -> Wand höher", ["aufstocken"], [pfeil(S(2000, -2600, 700), S(2000, -2600, 2800))])
            if hoch:
                g = hoch[0]["geo"]
                pruef(abs(g["z1_neu"] - 2800) <= 200 and g["z1"] == 1800, "Wand höher: bis zur Pfeilspitze (2,80 m)", str(g))
                rotstift.annehmen(doc, [hoch[0]["id"]])
                neu_teile = gebaut_auf("Rotstift::Neu Wand", hoch[0]["id"])
                pruef(len(neu_teile) == 1 and abs(neu_teile[0].Geometry.GetBoundingBox(True).Max.Z - g["z1_neu"]) < 1,
                      "Wand höher gebaut: rotes Stück obendrauf", str(len(neu_teile)))
                rotstift.zurueck(doc, [hoch[0]["id"]]); rotstift.verwerfen(doc, [hoch[0]["id"]])
            tief = fall("Pfeil auf der Wand nach unten -> Wand niedriger", ["kappen"], [pfeil(S(4000, -2600, 1700), S(4000, -2600, 1000))])
            if tief:
                g = tief[0]["geo"]
                pruef(abs(g["z1_neu"] - 1000) <= 200, "Wand niedriger: bis zur Pfeilspitze (1,00 m)", str(g))
                # eine offene Notiz an derselben Wand: sie soll dem Umbau folgen und beim Zuruecknehmen zurueckkehren
                notiz = rotstift.setzen(doc, [{"art": "notiz", "text": "Brüstung prüfen",
                                               "ziele": [{"id": str(vorne), "name": "Wand", "rolle": "wand", "kennung": ""}]}])[0]
                roh = doc.Strings.GetValue(rotstift.IM_MODELL, rotstift._modell_schluessel()) or ""
                pruef(notiz in roh, "Notiz liegt auch im Modell (.3dm)")
                os.remove(os.path.join(rotstift.ordner(doc), "vorschlaege.json"))
                pruef(any(x["id"] == notiz for x in rotstift.laden(doc)["liste"]), "nur die .3dm weitergegeben: Notiz kommt aus dem Modell zurück")
                rotstift.annehmen(doc, [tief[0]["id"]])
                nz = next(x for x in rotstift.laden(doc)["liste"] if x["id"] == notiz)["ziele"]
                folgt = [doc.Objects.FindId(System.Guid(z["id"])) for z in nz]
                pruef(nz and all(o is not None and o.Attributes.GetUserString("rs.bau") == tief[0]["id"]
                                 and not doc.Layers[o.Attributes.LayerIndex].FullPath.startswith("Rotstift::Abbruch") for o in folgt)
                      and all(z.get("kette") == [str(vorne)] for z in nz),
                      "Wand umgebaut: offene Notiz folgt dem neuen Wandstück", str(nz))
                rest = [o for o in rotstift._auf(doc, T + "::Wand") if o.Attributes.GetUserString("rs.bau") == tief[0]["id"]]
                pruef(rest and max(o.Geometry.GetBoundingBox(True).Max.Z for o in rest) <= g["z1_neu"] + 1,
                      "Wand niedriger gebaut: oben gekappt, Rest gelb als Abbruch", str(len(rest)))
                rotstift.zurueck(doc, [tief[0]["id"]])
                nz = next(x for x in rotstift.laden(doc)["liste"] if x["id"] == notiz)["ziele"]
                pruef([z["id"] for z in nz] == [str(vorne)] and not nz[0].get("kette"), "Umbau zurückgenommen: Notiz hängt wieder am Original", str(nz))
                rotstift.verwerfen(doc, [tief[0]["id"], notiz])

            kreis = [S(2500 + 600 * math.cos(2 * math.pi * i / 48.0), -4000 + 600 * math.sin(2 * math.pi * i / 48.0)) for i in range(49)]
            vorher_ids = set(x["id"] for x in rotstift.laden(doc)["liste"])
            rotstift.auswerten(doc, striche=[{"px": kreis, "farbe": "schwarz"}, {"px": _linie(S(3600, -3300), S(5200, -3300)), "farbe": "schwarz"}],
                               blick=zustand["blick"])
            kv = [x for x in rotstift.laden(doc)["liste"] if x["id"] not in vorher_ids]
            pruef([x["art"] for x in kv] == ["kurve", "kurve"] or (len(kv) == 1 and kv[0]["art"] == "kurve"),
                  "Schwarzer Stift -> Kurve statt Bauteil", str([x["art"] for x in kv]))
            alle_k = [c for x in kv for c in rotstift.kurven(x)]
            arten_k = sorted(type(c).__name__ for c in alle_k)
            pruef("ArcCurve" in arten_k and "LineCurve" in arten_k, "Kurven-Stift: Kreis wird Kreis, Linie wird Linie", str(arten_k))
            if kv:
                rotstift.annehmen(doc, [x["id"] for x in kv])
                k_obj = [o for x in kv for o in gebaut_auf("Rotstift::Kurven", x["id"])]
                pruef(len(k_obj) == len(alle_k), "Kurven gebaut: auf der Ebene Rotstift::Kurven", "%d von %d" % (len(k_obj), len(alle_k)))
                text = rotstift.aenderungen_text(doc)
                pruef(all(x["id"] in text for x in kv) and "Gebaut" in text, "Änderungen als Text: gebaute Kurven stehen drin")
                # Blick zurueck: Kamera verstellen, dann wiederherstellen
                k0 = Point3d(vp.CameraLocation)
                vp.SetCameraLocations(Point3d(X0, Y0, 0), Point3d(X0 + 20000, Y0 + 20000, 20000))
                rotstift.ansicht_zurueck(doc, kv[0]["id"])
                pruef(vp.CameraLocation.DistanceTo(k0) < 5, "Doppelklick: Blick wie beim Zeichnen", "Abstand %.0f mm" % vp.CameraLocation.DistanceTo(k0))
                rotstift.zurueck(doc, [x["id"] for x in kv]); rotstift.verwerfen(doc, [x["id"] for x in kv])
                pruef(not [o for x in kv for o in gebaut_auf("Rotstift::Kurven", x["id"])], "Kurven zurückgenommen: nichts bleibt")
            doc.Objects.Delete(vorne, True)
            vp.Camera35mmLensLength = linse0
        except Exception:
            import traceback
            pruef(False, "Neue Gesten (Höhe, Kurve, Blick)", traceback.format_exc()[-500:])

        # --- der Stift selbst laesst sich laden (Tippfehler wuerden hier auffallen)
        try:
            import importlib
            import rs_stift
            importlib.reload(rs_stift)
            pruef(callable(rs_stift.lauf), "Stift-Modul lädt")
        except Exception as ex:
            pruef(False, "Stift-Modul lädt", str(ex))

        # --- Fenster und KI-Schluesselablage (je nach System: Windows-Datenschutz oder macOS-Schluesselbund)
        try:
            import rs_panel
            pruef(rs_panel.ki_dialog(False) is not None, "Fenster „KI einrichten“ lässt sich aufbauen")
        except Exception as ex:
            pruef(False, "Fenster „KI einrichten“ lässt sich aufbauen", str(ex))
        try:
            import rs_ki
            probe = "rotstift_selbsttest"
            rs_ki.schluessel_setzen(probe, "probe-123")
            gelesen = rs_ki.schluessel(probe)
            rs_ki.schluessel_setzen(probe, "")
            weg = rs_ki.schluessel(probe) in ("", None)
            pruef(gelesen == "probe-123" and weg, "KI-Schlüssel: speichern, lesen, löschen (%s)" % ("macOS-Schlüsselbund" if rs_ki._MAC else "Windows-Datenschutz"),
                  "gelesen=%r, danach leer=%s" % (gelesen == "probe-123", weg))
        except Exception as ex:
            pruef(False, "KI-Schlüssel: speichern, lesen, löschen", str(ex))
    except Exception:
        import traceback
        pruef(False, "Selbsttest abgebrochen", traceback.format_exc()[-700:])
    finally:
        # --- aufraeumen: nur die Probeszene und die Test-Vorschauen (Kennung T...)
        try:
            for x in rotstift.laden(doc)["liste"]:
                rotstift._vorschau_weg(doc, x["id"])
        except Exception:
            pass
        for pfad in (T, "Rotstift::", "Rotstift Roh"):
            for o in rotstift._auf(doc, pfad):
                bb = o.Geometry.GetBoundingBox(True)
                if bb.Max.X < X0 + 40000 and bb.Max.Y < Y0 + 30000:
                    doc.Objects.Delete(o.Id, True)
        for name in (T + "::Wand", T + "::Möbel", T, "Rotstift Roh::Zeug", "Rotstift Roh"):
            i = doc.Layers.FindByFullPath(name, -1)
            if i >= 0:
                doc.Layers.Delete(i, True)
        try:
            st.get("vorschau", {}).pop(rotstift.ordner(doc), None)
            shutil.rmtree(rotstift.ordner(doc), True)
            rotstift.modell_ablage_loeschen(doc)
        except Exception:
            pass
        sc.sticky.pop("rotstift_kfg", None)
        vp.SetCameraLocations(merk[1], merk[0])
        st["verlauf"] = merk[2]; st["stapel"] = merk[3]; st["status"] = merk[4]
        doc.Views.Redraw()
    gut = sum(1 for e in E if e[0])
    zeilen = ["%s  %s%s" % ("ok    " if e[0] else "FEHLER", e[1], ("  (" + e[2] + ")") if (e[2] and not e[0]) else "") for e in E]
    zeilen += ["hinweis  " + z for z in zusatz]
    zeilen.append("Selbsttest: %d von %d in Ordnung" % (gut, len(E)))
    rotstift.status(zeilen[-1])
    return zeilen
