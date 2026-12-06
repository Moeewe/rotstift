# -*- coding: utf-8 -*-
"""Rotstift - im Modell skizzieren, das Modell aendert sich.

Ein Stift, keine Befehle je Strichart. Was ein Strich bedeutet, ergibt sich aus seiner Form
(geste.py) und aus dem, was er im Modell trifft:

  Kritzel / Kreuz auf einer Wand      -> Abbruch
  Kritzel / Kreuz auf Moebeln         -> Moebel weg
  Linie entlang einer Wand            -> Tuer / Fenster
  kurze Linie quer durch eine Wand    -> Tuer
  Linie / Linienzug im freien Raum    -> neue Wand
  Schleife im freien Raum             -> Zone
  Schleife um Moebel + Pfeil          -> verschieben
  Pfeil von einem Moebel weg          -> verschieben
  Pfeil durch eine Wand               -> Tuer
  Handschrift, alles Unklare          -> Notiz mit Bild fuer die KI

Jede Deutung erscheint zuerst als Vorschau (rot = neu, gelb = Abbruch, blau = Oeffnung) - eine Ueberlagerung,
kein Objekt im Dokument. Gebaut wird erst nach Zustimmung. Eine Vorschau durchstreichen = verwerfen.

Aufbau: Der Stift (rs_stift.py) liefert Striche in Bildpunkten samt "Blick" (eingefrorene Kamera). auswerten()
schiesst Sehstrahlen ins Modell, geste.py erkennt die Form, _deuten() macht daraus Vorschlaege in
rotstift_daten/vorschlaege.json. annehmen() baut ueber einen Adapter (direkt oder leo16).

Befehle: RsPanel, Rotstift, RsOk, RsNein, RsAnders, RsRueck, RsLeer, RsZurueck, RsSag   (siehe ANLEITUNG.md)
KI-Schnittstelle: lage, setzen, annehmen, verwerfen, anders, frage, wandgeo_bei, erledigt   (siehe AGENT.md)
"""
import collections
import json
import math
import os
import sys
import time

import System
import Rhino
from Rhino.Geometry import BoundingBox, Box, Brep, Extrusion, Interval, Line, Mesh, Plane, Point2d, Point3d, Ray3d, Vector3d
from Rhino.Geometry.Intersect import Intersection

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path:
    sys.path.insert(0, HIER)
import geste

WURZEL = "0 Rotstift"
E_STIFT = WURZEL + "::Stift"
E_ALT = WURZEL + "::Erledigt"
E_VOR = WURZEL + "::Vorschau"
FARBE = {"Stift": (220, 0, 60), "Erledigt": (160, 160, 160), "Neu": (200, 30, 30), "Abbruch": (240, 190, 0),
         "Öffnung": (30, 120, 220), "Weg": (40, 150, 70), "Notiz": (220, 0, 140), "Kurve": (30, 30, 30)}
GRUPPE = {"wand_neu": "Neu", "raum": "Neu", "abbruch": "Abbruch", "abbruch_ganz": "Abbruch", "moebel_weg": "Abbruch",
          "tuer": "Öffnung", "fenster": "Öffnung", "zone": "Weg", "weg": "Weg", "verschieben": "Weg", "notiz": "Notiz",
          "gh": "Notiz", "aufstocken": "Neu", "kappen": "Abbruch", "kurve": "Kurve"}
NAME = {"wand_neu": "Neue Wand", "raum": "Raum", "abbruch": "Abbruch", "abbruch_ganz": "Abbruch ganze Wand",
        "moebel_weg": "Möbel weg", "tuer": "Tür", "fenster": "Fenster", "zone": "Zone", "weg": "Laufweg",
        "verschieben": "Verschieben", "notiz": "Notiz für KI", "gh": "GH", "aufstocken": "Wand höher", "kappen": "Wand niedriger",
        "kurve": "Kurve"}
STANDARD = {
    "adapter": "direkt",          # direkt = Geometrie im Dokument aendern; leo16 = Daten schreiben, Projektskripte bauen
    "boden_z": 0.0,
    "wand_dicke": 150.0,
    "wand_hoehe": 0.0,            # 0 = wie die vorhandenen Waende
    "tuer": [1010.0, 0.0, 2135.0],   # Breite, Unterkante, Oberkante
    "fenster": [1000.0, 2200.0],     # Bruestung, Sturz
    "pause": 1.5,                 # Sekunden Ruhe, bevor ausgewertet wird
    "ausschliessen": ["0 Rotstift", "0 Skizze", "8 Blatt", "9 System", "7 Darstellung", "Rotstift::Abbruch"],
    "rollen": [
        {"rolle": "glas", "ebene": ["glas", "fenster"], "ifc": ["IfcWindow", "IfcCurtainWall"]},
        {"rolle": "wand", "ebene": ["wand", "wall"], "ifc": ["IfcWall"]},
        {"rolle": "moebel", "ebene": ["ausstattung", "möbel", "moebel", "furniture"],
         "ifc": ["IfcFurnishingElement", "IfcFurniture"], "userstring": ["ps.teil", "ausstattung"]},
    ],
}


# ------------------------------------------------------------------------------------------------ Ablage
def ordner(doc):
    basis = os.path.dirname(doc.Path) if doc.Path else os.path.join(os.path.expanduser("~"), "Documents")
    o = os.path.join(basis, "rotstift_daten")
    extra = _vorrang().get("unterordner")
    if extra:
        o = os.path.join(o, extra)
    os.makedirs(o, exist_ok=True)
    return o


def _vorrang():
    """Voruebergehende Einstellungen (Selbsttest), haben Vorrang vor konfig.json."""
    import scriptcontext as sc
    return sc.sticky.get("rotstift_kfg") or {}


def konfig(doc):
    k = json.loads(json.dumps(STANDARD))
    v = _vorrang()
    if not v.get("ohne_datei"):
        p = os.path.join(ordner(doc), "konfig.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                k.update(json.load(f))
    k.update(v)
    return k


IM_MODELL = "Rotstift"                    # Abschnitt in doc.Strings: die Vorschlaege reisen mit der .3dm


def _modell_schluessel():
    extra = _vorrang().get("unterordner")
    return "vorschlaege" + ("::" + extra if extra else "")


def modell_ablage_loeschen(doc):
    """Die Kopie im Modell entfernen (Selbsttest raeumt so hinter sich auf)."""
    for e in ("", ".stand", ".hash"):
        try:
            doc.Strings.Delete(IM_MODELL, _modell_schluessel() + e)
        except Exception:
            pass


def _modell_stand(doc):
    try:
        return float(doc.Strings.GetValue(IM_MODELL, _modell_schluessel() + ".stand") or 0)
    except Exception:
        return 0.0


def _aus_modell(doc):
    try:
        t = doc.Strings.GetValue(IM_MODELL, _modell_schluessel())
        d = json.loads(t) if t else None
        if isinstance(d, dict) and isinstance(d.get("liste"), list):
            d.setdefault("zaehler", len(d["liste"]))
            return d
    except Exception:
        pass
    return None


def _ins_modell(doc, d):
    try:
        doc.Strings.SetString(IM_MODELL, _modell_schluessel(), json.dumps(d, ensure_ascii=False))
        doc.Strings.SetString(IM_MODELL, _modell_schluessel() + ".stand", repr(d.get("stand", 0)))
    except Exception as ex:
        _sag("Vorschläge ließen sich nicht im Modell ablegen (%s) – sie liegen weiter in rotstift_daten" % ex)


def laden(doc):
    """Vorschlaege lesen: aus rotstift_daten/vorschlaege.json neben der .3dm und aus dem Modell selbst; der neuere Stand gilt.
    So kommen Notizen mit, wenn nur die .3dm weitergegeben wird."""
    d = _laden_datei(doc)
    if _modell_stand(doc) > float(d.get("stand", 0) if d else 0):
        m = _aus_modell(doc)
        if m is not None:
            return m
    return d or {"zaehler": 0, "liste": []}


def _laden_datei(doc):
    p = os.path.join(ordner(doc), "vorschlaege.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("liste"), list):
                d.setdefault("zaehler", len(d["liste"]))
                return d
            raise ValueError("unerwarteter Aufbau")
        except Exception as ex:                      # beschaedigte Datei: beiseitelegen und leer weitermachen statt jeden Befehl zu sperren
            try:
                os.replace(p, p + ".defekt")
            except Exception:
                pass
            _sag("vorschlaege.json war nicht lesbar (%s) – als .defekt beiseitegelegt, es geht leer weiter" % ex)
    return None


def speichern(doc, d):
    """Erst in eine Nebendatei schreiben, dann austauschen: ein Abbruch mittendrin laesst die alte Datei heil.
    Dazu eine Kopie ins Modell (doc.Strings), damit die Notizen mit der .3dm reisen."""
    try:
        _abgleich(doc, d)                            # offene Notizen folgen umgebauten Bauteilen (Vorschau inklusive)
    except Exception as ex:
        _sag("Abgleich der Ziele: %s" % ex)
    import hashlib
    inhalt = json.dumps({k: x for k, x in d.items() if k != "stand"}, ensure_ascii=False, sort_keys=True)
    h = hashlib.md5(inhalt.encode("utf-8")).hexdigest()
    try:
        alt_h = doc.Strings.GetValue(IM_MODELL, _modell_schluessel() + ".hash")
    except Exception:
        alt_h = None
    if h != alt_h or not d.get("stand"):          # nur bei echter Aenderung: sonst gaelte das Modell schon beim Ansehen als geaendert
        d["stand"] = max(time.time(), float(d.get("stand", 0)) + 0.001, _modell_stand(doc) + 0.001)
        _ins_modell(doc, d)
        try:
            doc.Strings.SetString(IM_MODELL, _modell_schluessel() + ".hash", h)
        except Exception:
            pass
    p = os.path.join(ordner(doc), "vorschlaege.json")
    with open(p + ".neu", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    for versuch in range(6):
        try:
            os.replace(p + ".neu", p)
            return
        except PermissionError:                      # Windows: Virenscanner oder Indexdienst haelt die Datei kurz fest
            time.sleep(0.03 * (versuch + 1))
    with open(p, "w", encoding="utf-8") as f:        # letzter Ausweg: direkt schreiben (wie frueher)
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        os.remove(p + ".neu")
    except Exception:
        pass


def _zustand():
    import scriptcontext as sc
    st = sc.sticky.setdefault("rotstift", {})
    for k, v in (("stift", False), ("farbe", "rot"), ("stapel", None), ("live", None), ("verlauf", []), ("aktionen", []),
                 ("status", "Bereit"), ("dicke", 5.0)):
        st.setdefault(k, v)
    return st


def _sag(text):
    Rhino.RhinoApp.WriteLine("[Rotstift] " + text)


# ------------------------------------------------------------------------------------------------ Ebenen
def _ebene(doc, pfad, farbe=(120, 120, 120), sichtbar=True):
    idx = doc.Layers.FindByFullPath(pfad, -1)
    if idx >= 0:
        if not sichtbar and doc.Layers[idx].IsVisible:
            L = doc.Layers[idx]; L.IsVisible = False; L.SetPersistentVisibility(False)
        return idx
    eltern = System.Guid.Empty
    teile = pfad.split("::")
    j = -1
    for i in range(len(teile)):
        p = "::".join(teile[: i + 1]); j = doc.Layers.FindByFullPath(p, -1)
        if j < 0:
            L = Rhino.DocObjects.Layer(); L.Name = teile[i]; L.ParentLayerId = eltern
            L.Color = System.Drawing.Color.FromArgb(*farbe); L.PlotWeight = 0.5
            j = doc.Layers.Add(L)
        eltern = doc.Layers[j].Id
    if not sichtbar and doc.Layers[j].IsVisible:
        L = doc.Layers[j]; L.IsVisible = False; L.SetPersistentVisibility(False)
    return j


def _ebenen(doc):
    return                                     # die Vorschau braucht keine Ebenen mehr (reine Ueberlagerung)
    for g in ("Neu", "Abbruch", "Öffnung", "Weg", "Notiz"):
        _ebene(doc, E_VOR + "::" + g, FARBE[g])


def _pfad(doc, o):
    return doc.Layers[o.Attributes.LayerIndex].FullPath


def _auf(doc, pfad_anfang):
    out = []                                  # nur die passenden Ebenen abfragen, nicht das ganze Dokument
    for lay in doc.Layers:
        if lay is None or lay.IsDeleted or not lay.FullPath.startswith(pfad_anfang):
            continue
        out += list(doc.Objects.FindByLayer(lay) or [])
    return out


# ------------------------------------------------------------------------------------------------ Ziele im Modell
def _rolle(o, pfad, kfg):
    ifc = o.Attributes.GetUserString("IfcClass") or ""
    p = pfad.lower()
    for r in kfg["rollen"]:
        if any(ifc.startswith(i) for i in r.get("ifc", [])) or any(e in p for e in r.get("ebene", [])):
            return r["rolle"]
        us = r.get("userstring")
        if us and (o.Attributes.GetUserString(us[0]) or "").startswith(us[1]):
            return r["rolle"]
    return None


def _ziel(o, rolle, pfad):
    """Ein Bauteil als treffbarer Koerper (oder None, wenn es keinen Koerper hat)."""
    g = o.Geometry
    bb = g.GetBoundingBox(True)
    if not bb.IsValid:
        return None
    if isinstance(o, Rhino.DocObjects.InstanceObject) or rolle == "moebel":
        if bb.Diagonal.Z < 1.0:
            return None
        geo = Box(bb).ToBrep()
        if geo is None:                          # flaches Teil ohne Dicke (Spiegel, Tafel): kein treffbarer Koerper
            return None
    elif isinstance(g, Brep):
        geo = g
    elif isinstance(g, Extrusion):
        geo = g.ToBrep()
    elif isinstance(g, Mesh):
        geo = g
    else:
        return None
    a = o.Attributes
    return {"id": str(o.Id), "rolle": rolle, "geo": geo, "bb": bb, "ebene": pfad,
            "name": a.GetUserString("IfcName") or a.Name or pfad.split("::")[-1],
            "kennung": a.GetUserString("ps.id") or a.Name or ""}


def _einmal(schluessel, text):
    """Eine Meldung nur einmal je Rhino-Sitzung in die Befehlszeile schreiben."""
    gesagt = _zustand().setdefault("gesagt", set())
    if schluessel not in gesagt:
        gesagt.add(schluessel)
        Rhino.RhinoApp.WriteLine(text)


def _erkenner_da():
    """Der Form-Erkenner braucht numpy. Fehlt es, laeuft alles andere normal; Hinweis nur einmal."""
    st = _zustand()
    if "numpy" not in st:
        try:
            import numpy  # noqa: F401
            st["numpy"] = True
        except Exception:
            st["numpy"] = False
            Rhino.RhinoApp.WriteLine("[Rotstift] Hinweis: Zusatz-Erkenner aus (numpy fehlt). Wände, Türen, Fenster und "
                                     "Möbel auf benannten Ebenen funktionieren normal.")
    return st["numpy"]


def _gelernt(doc, kfg, mit, ohne):
    """Rollen fuer Objekte ohne Angaben, gelernt an den Objekten mit Angaben (rs_erkenner). Rueckgabe: [(Objekt, Ebene,
    Rolle, Sicherheit)]. Das Ergebnis wird je Dokument gemerkt, solange sich die Menge der Objekte nicht aendert."""
    import rs_erkenner
    koerper = (Brep, Extrusion, Mesh, Rhino.Geometry.InstanceReferenceGeometry)
    bekannt, rest = list(mit), []
    for o, pfad in ohne:
        if not isinstance(o.Geometry, koerper):
            continue
        if rs_erkenner.klasse_aus_ebene(pfad):       # die Ebene nennt etwas anderes (Balken, Stuetze ...): Gegenbeispiel
            bekannt.append((o, rs_erkenner.ANDERES))
        else:
            rest.append((o, pfad))
    if not rest:
        return []
    st = _zustand().setdefault("erkenner", {})
    eintrag = st.setdefault(doc.RuntimeSerialNumber, {"ablage": {}, "marke": None, "ergebnis": {}})
    marke = (len(bekannt), hash(tuple(str(o.Id) for o, _p in rest)))
    if eintrag["marke"] != marke:
        eintrag["ergebnis"] = rs_erkenner.rollen_erkennen(bekannt, [o for o, _p in rest], kfg.get("boden_z", 0.0), eintrag["ablage"])
        eintrag["marke"] = marke
    erg = eintrag["ergebnis"]
    return [(o, pfad, erg[str(o.Id)][0], erg[str(o.Id)][1]) for o, pfad in rest if str(o.Id) in erg]


def ziele(doc, kfg):
    """Sichtbare Bauteile mit Rolle (wand, glas, moebel) als treffbare Koerper."""
    out = []
    mit, ohne = [], []
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = False
    for o in doc.Objects.GetObjectList(s):
        lay = doc.Layers[o.Attributes.LayerIndex]
        if not lay.IsVisible:
            continue
        pfad = lay.FullPath
        if any(pfad.startswith(a) for a in kfg["ausschliessen"]):
            continue
        if kfg.get("nur_ebenen") is not None and not any(pfad.startswith(a) for a in kfg["nur_ebenen"]):
            continue
        rolle = _rolle(o, pfad, kfg)
        if not rolle:
            ohne.append((o, pfad))
            continue
        z = _ziel(o, rolle, pfad)
        if z is not None:
            out.append(z); mit.append((o, rolle))
    # Objekte ohne Angaben: gleichen sie Bauteilen mit Angaben im selben Modell deutlich, bekommen sie deren Rolle
    if kfg.get("lernen_form", True) and ohne and len(mit) >= 12 and _erkenner_da():
        try:
            for o, pfad, rolle, sicher in _gelernt(doc, kfg, mit, ohne):
                z = _ziel(o, rolle, pfad)
                if z is not None:
                    z["erkannt"] = sicher
                    out.append(z)
        except Exception as ex:
            _einmal("erkenner_fehler", "[Rotstift] Erkenner übersprungen: %s" % ex)
    # Modell ohne Bauteildaten (keine IFC-Klassen, keine sprechenden Ebenen): Bauteile an ihrer Form erkennen
    if kfg.get("erkennen", True) and sum(1 for z in out if z["rolle"] in ("wand", "moebel")) < 3:
        out += _erkennen(doc, kfg, set(z["id"] for z in out))
    if kfg.get("grasshopper", True):
        out += gh_ziele()
    return out


def _erkennen(doc, kfg, schon):
    """Geschlossene Koerper ohne Angaben nach ihrer Form einordnen: schlank und raumhoch = Wand, klein auf dem Boden = Moebel."""
    out = []
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = False
    for o in doc.Objects.GetObjectList(s):
        if str(o.Id) in schon or len(out) > 1500:
            continue
        lay = doc.Layers[o.Attributes.LayerIndex]
        pfad = lay.FullPath
        if not lay.IsVisible or any(pfad.startswith(a) for a in kfg["ausschliessen"]):
            continue
        if kfg.get("nur_ebenen") is not None and not any(pfad.startswith(a) for a in kfg["nur_ebenen"]):
            continue
        g = o.Geometry
        if isinstance(g, Extrusion):
            g = g.ToBrep()
        if not isinstance(g, Brep) or not g.IsSolid:
            continue
        bb = g.GetBoundingBox(True)
        hoch = bb.Diagonal.Z
        unten = bb.Min.Z - kfg["boden_z"]
        z = {"id": str(o.Id), "geo": g, "bb": bb, "ebene": pfad, "kennung": o.Attributes.Name or "", "erkannt": True}
        ax = _achse(z)
        lang = ax["s1"] - ax["s0"]; dick = ax["dicke"]
        if hoch >= 1500 and 40 <= dick <= 600 and lang >= 2.5 * dick and abs(unten) < 300:
            z.update({"rolle": "wand", "name": o.Attributes.Name or "Wand (an der Form erkannt)"})
        elif 250 <= hoch <= 2400 and lang <= 5000 and abs(unten) < 150:
            z.update({"rolle": "moebel", "name": o.Attributes.Name or "Möbel (an der Form erkannt)"})
        else:
            continue
        out.append(z)
    return out


def gh_ziele(grenze=3000):
    """Sichtbare Grasshopper-Geometrie (GH1) als Ziele: jeder Treffer kennt Komponente und Ausgang."""
    try:
        info = Rhino.PlugIns.PlugIn.GetPlugInInfo(Rhino.PlugIns.PlugIn.IdFromName("Grasshopper"))
        if info is None or not info.IsLoaded:
            return []                       # Grasshopper nicht eigens laden
        import clr
        clr.AddReference("Grasshopper")
        import Grasshopper
        from Grasshopper.Kernel import IGH_Component, IGH_Param
    except Exception:
        return []
    out = []

    def koerper(v):
        if isinstance(v, (Brep, Mesh)):
            return v
        if isinstance(v, Rhino.Geometry.Box):
            return v.ToBrep() if v.IsValid else None
        if isinstance(v, (Extrusion, Rhino.Geometry.Surface, Rhino.Geometry.SubD)):
            return v.ToBrep()
        return None

    def sammeln(ghd, obj, param, komp_name, komp_nick, kid, ausgang):
        try:
            daten = list(param.VolatileData.AllData(True))
        except Exception:
            return
        for i, goo in enumerate(daten):
            if len(out) >= grenze:
                return
            try:
                geo = koerper(getattr(goo, "Value", None))
            except Exception:
                geo = None
            if geo is None:
                continue
            bb = geo.GetBoundingBox(True)
            if not bb.IsValid:
                continue
            out.append({"id": "gh:%s:%s:%d" % (kid, ausgang, i), "rolle": "gh", "geo": geo, "bb": bb, "ebene": "Grasshopper",
                        "name": komp_nick or komp_name, "kennung": "GH",
                        "gh": {"komponente": kid, "name": komp_name, "nickname": komp_nick, "ausgang": ausgang, "index": i,
                               "anzahl": len(daten), "dokument": ghd.DisplayName or ""}})

    def stromauf(obj, tiefe=0, weg="", gesehen=None):
        """Regler und freie Eingaben, von denen diese Komponente abhaengt (mit Weg dorthin)."""
        gesehen = gesehen if gesehen is not None else set()
        res = []
        params = list(obj.Params.Input) if isinstance(obj, IGH_Component) else [obj]
        for p in params:
            for s in p.Sources:
                o = s.Attributes.GetTopLevel.DocObject
                w = "%s <- %s.%s" % (weg, obj.NickName, p.Name) if isinstance(obj, IGH_Component) else weg
                schluessel = (str(o.InstanceGuid), w)
                if schluessel in gesehen:
                    continue
                gesehen.add(schluessel)
                o = getattr(o, "__implementation__", o)
                if o.GetType().Name == "GH_NumberSlider":
                    res.append({"regler": str(o.InstanceGuid), "name": o.NickName, "wert": float(str(o.CurrentValue).replace(",", ".")),
                                "min": float(str(o.Slider.Minimum).replace(",", ".")), "max": float(str(o.Slider.Maximum).replace(",", ".")),
                                "weg": w.strip(" <-")})
                elif tiefe < 10 and len(res) < 40:
                    res += stromauf(o, tiefe + 1, w, gesehen)
        return res

    kette = {}
    try:
        for ghd in list(Grasshopper.Instances.DocumentServer):
            if ghd is None or not ghd.Enabled:
                continue
            for obj in ghd.Objects:
                try:
                    if getattr(obj, "Hidden", False) or getattr(obj, "Locked", False):
                        continue
                    kid = str(obj.InstanceGuid)
                    vorher = len(out)
                    if isinstance(obj, IGH_Component):
                        for p in obj.Params.Output:
                            sammeln(ghd, obj, p, obj.Name, obj.NickName, kid, p.Name)
                    elif isinstance(obj, IGH_Param):
                        sammeln(ghd, obj, obj, obj.Name, obj.NickName, kid, obj.Name)
                    if len(out) > vorher:            # nur fuer Komponenten mit sichtbarer Geometrie
                        try:
                            kette[kid] = stromauf(obj)
                        except Exception:
                            kette[kid] = []
                        fehler = []
                        try:
                            from Grasshopper.Kernel import GH_RuntimeMessageLevel as ML
                            fehler = list(obj.RuntimeMessages(ML.Error)) + list(obj.RuntimeMessages(ML.Warning))
                        except Exception:
                            pass
                        for z in out[vorher:]:
                            z["gh"]["regler"] = kette[kid]
                            z["gh"]["meldungen"] = [str(m) for m in fehler][:5]
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _clips(doc, vp):
    """Schnittebenen, die in diesem Ansichtsfenster wirken (Normale zeigt zur sichtbaren Seite)."""
    out = []
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = False
    s.ObjectTypeFilter = Rhino.DocObjects.ObjectType.ClipPlane
    for o in doc.Objects.GetObjectList(s):
        try:
            g = o.Geometry
            if vp.Id in list(g.ViewportIds()) and doc.Layers[o.Attributes.LayerIndex].IsVisible:
                out.append(g.Plane)
        except Exception:
            pass
    return out


def _weg_geschnitten(p, clips):
    return any((p - c.Origin) * c.Normal < -1.0 for c in clips)


def _schuss(a, r, zl, clips):
    """Erster sichtbarer Treffer des Strahls: (Abstand, Punkt, Ziel) oder None."""
    best = None
    linie = Line(a, a + r * 1.0e6)
    for z in zl:
        bb = z["bb"]
        ok, _iv = Intersection.LineBox(linie, bb, 1.0)
        if not ok:
            continue
        g = z["geo"]
        if isinstance(g, Brep) and g.IsSolid and bb.Contains(a) and g.IsPointInside(a, 1.0, False):
            return (0.0, a, z)        # Strich liegt im Bauteil (Grundriss, Schnitthoehe)
        start = a
        for _ in range(4):
            if isinstance(g, Mesh):
                t = Intersection.MeshRay(g, Ray3d(start, r))
                p = start + r * t if t >= 0 else None
            else:
                hits = Intersection.RayShoot(Ray3d(start, r), [g], 1)
                p = hits[0] if hits is not None and len(hits) else None
            if p is None:
                break
            if _weg_geschnitten(p, clips):
                start = p + r * 5.0
                continue
            dd = p.DistanceTo(a)
            if best is None or dd < best[0]:
                best = (dd, p, z)
            break
    return best


def _strahl(vp, p):
    """Sehstrahl durch den Strichpunkt, vom Auge aus (der Strich darf vor oder hinter Bauteilen liegen)."""
    if vp.IsPerspectiveProjection:
        a = Point3d(vp.CameraLocation)
        r = p - a
        r.Unitize()
        return a, r
    r = Vector3d(vp.CameraDirection)
    r.Unitize()
    return p - r * 2.0e5, r


def _boden(a, r, z):
    if abs(r.Z) < 1e-6:
        return None
    t = (z - a.Z) / r.Z
    return (a.X + r.X * t, a.Y + r.Y * t) if t > 0 else None


_ACHSE = {}


def _achse(z):
    """Wandachse im Grundriss aus den Eckpunkten (Hauptachse)."""
    if z["id"] in _ACHSE:
        return _ACHSE[z["id"]]
    g = z["geo"]
    pts = [(v.Location.X, v.Location.Y) for v in g.Vertices] if isinstance(g, Brep) else []
    if len(pts) < 4:
        pts = [(c.X, c.Y) for c in z["bb"].GetCorners()]
    n = float(len(pts))
    mx = sum(p[0] for p in pts) / n; my = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - mx) ** 2 for p in pts); syy = sum((p[1] - my) ** 2 for p in pts)
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts)
    w = 0.5 * math.atan2(2 * sxy, sxx - syy)
    dx, dy = math.cos(w), math.sin(w)
    s = [(p[0] - mx) * dx + (p[1] - my) * dy for p in pts]
    t = [-(p[0] - mx) * dy + (p[1] - my) * dx for p in pts]
    tm = (min(t) + max(t)) / 2.0
    a = {"o": (mx - dy * tm, my + dx * tm), "d": (dx, dy), "s0": min(s), "s1": max(s), "dicke": max(t) - min(t),
         "z0": z["bb"].Min.Z, "z1": z["bb"].Max.Z, "winkel": w}
    _ACHSE[z["id"]] = a
    return a


def _achse_lokal(z, pts, rasterwinkel):
    """Achse eines verwinkelten Wandkoerpers an der getroffenen Stelle: Dicke und gerades Stueck abtasten."""
    g = z["geo"]
    n = None
    for p in pts:
        try:
            ok, _cp, _ci, _s, _t, nrm = g.ClosestPoint(p, 50.0)
        except Exception:
            ok = False
        if ok and abs(nrm.Z) < 0.3:
            h = Vector3d(nrm.X, nrm.Y, 0); h.Unitize()
            if n is None:
                n = h
            elif h * n > 0.7:
                n = n + h
    seitlich = n is not None
    if seitlich:
        n.Unitize()
    else:                                   # von oben getroffen: Strichrichtung am Raster ausrichten
        dx, dy = pts[-1].X - pts[0].X, pts[-1].Y - pts[0].Y
        w = math.atan2(dy, dx) if math.hypot(dx, dy) > 100 else rasterwinkel
        w = rasterwinkel + round((w - rasterwinkel) / (math.pi / 2)) * (math.pi / 2)
        n = Vector3d(-math.sin(w), math.cos(w), 0)
    drin = lambda q: g.IsPointInside(q, 1.0, True)
    m = None
    for p in sorted(pts, key=lambda q: q.DistanceTo(pts[len(pts) // 2])):
        for q in ((p - n * 20.0, p + n * 20.0) if seitlich else (p, p - Vector3d.ZAxis * 20.0)):
            if drin(q):
                m = q; break
        if m is not None:
            break
    if m is None:
        return None

    def weit(start, r, schritt, grenze):
        k = 0
        while k < grenze and drin(start + r * (schritt * (k + 1))):
            k += 1
        return schritt * k
    tp, tm = weit(m, n, 10.0, 150), weit(m, -n, 10.0, 150)
    c = m + n * ((tp - tm) / 2.0)
    d = Vector3d.CrossProduct(Vector3d.ZAxis, n); d.Unitize()
    sp, sm = weit(c, d, 50.0, 1200), weit(c, -d, 50.0, 1200)
    return {"o": (c.X, c.Y), "d": (d.X, d.Y), "s0": -sm, "s1": sp, "dicke": tp + tm + 10.0,
            "z0": z["bb"].Min.Z, "z1": z["bb"].Max.Z, "winkel": math.atan2(d.Y, d.X)}


def _st(ax, x, y):
    dx, dy = ax["d"]; ox, oy = ax["o"]
    return (x - ox) * dx + (y - oy) * dy, -(x - ox) * dy + (y - oy) * dx


def _wandgeo(z, a, b, ax=None):
    ax = ax or _achse(z)
    a, b = max(min(a, b), ax["s0"]), min(max(a, b), ax["s1"])
    P = lambda s: [round(ax["o"][0] + ax["d"][0] * s), round(ax["o"][1] + ax["d"][1] * s)]
    return {"wand": z["id"], "p0": P(a), "p1": P(b), "w0": P(ax["s0"]), "w1": P(ax["s1"]),
            "dicke": round(ax["dicke"]), "z0": round(ax["z0"]), "z1": round(ax["z1"])}


def kasten(p0, p1, dicke, z0, z1, verl=0.0):
    a = Point3d(p0[0], p0[1], 0); b = Point3d(p1[0], p1[1], 0)
    x = b - a; L = x.Length
    if L < 1:
        return None
    x.Unitize(); y = Vector3d.CrossProduct(Vector3d.ZAxis, x)
    return Box(Plane(a, x, y), Interval(-verl, L + verl), Interval(-dicke / 2.0, dicke / 2.0), Interval(z0, z1)).ToBrep()


# ------------------------------------------------------------------------------------------------ Blick, Stapel, Verlauf
class Blick(object):
    """Eingefrorene Ansicht: Kamera, Bildgroesse und Schnittebenen in dem Moment, in dem gezeichnet wurde.
    Verhaelt sich fuer die Auswertung wie ein Rhino-Ansichtsfenster, haengt aber nicht mehr an der Live-Kamera."""

    def __init__(self, vp, doc):
        self.info = Rhino.DocObjects.ViewportInfo(vp)
        self.Id = vp.Id
        self.Name = vp.Name
        self.IsPerspectiveProjection = bool(vp.IsPerspectiveProjection)
        self.CameraLocation = Point3d(vp.CameraLocation)
        self.CameraDirection = Vector3d(vp.CameraDirection)
        self.CameraTarget = Point3d(vp.CameraTarget)
        self.Size = System.Drawing.Size(vp.Size.Width, vp.Size.Height)
        self._xf = self.info.GetXform(Rhino.DocObjects.CoordinateSystem.World, Rhino.DocObjects.CoordinateSystem.Screen)
        self.clips = _clips(doc, vp)
        self.schluessel = _blick_schluessel(vp)

    def WorldToClient(self, p):
        q = Point3d(p); q.Transform(self._xf)
        return Point2d(q.X, q.Y)

    def ClientToWorld(self, pt):
        return self.info.GetFrustumLine(pt.X, pt.Y)

    def gleich(self, vp):
        return str(vp.Id) == str(self.Id) and _blick_schluessel(vp) == self.schluessel


def _blick_schluessel(vp):
    c = vp.CameraLocation; d = vp.CameraDirection; L = d.Length or 1.0
    return (round(c.X), round(c.Y), round(c.Z), round(d.X / L, 4), round(d.Y / L, 4), round(d.Z / L, 4),
            bool(vp.IsPerspectiveProjection), vp.Size.Width, vp.Size.Height)


def _strahl_px(blick, x, y):
    """Sehstrahl durch einen Bildpunkt: (Startpunkt, Richtung)."""
    ln = blick.ClientToWorld(Point2d(x, y))
    d = Vector3d(blick.CameraDirection); d.Unitize()
    nah, fern = (ln.From, ln.To) if (ln.From - blick.CameraLocation) * d <= (ln.To - blick.CameraLocation) * d else (ln.To, ln.From)
    if blick.IsPerspectiveProjection:
        a = Point3d(blick.CameraLocation)
        r = fern - a
        r.Unitize()
        return a, r
    return nah - d * 2.0e5, d


def _ansicht(doc, blick=None):
    """Live-Ansicht zu einem Blick, sonst die aktive (Layouts ausgenommen)."""
    if blick is not None:
        for v in doc.Views.GetStandardRhinoViews():
            if str(v.ActiveViewport.Id) == str(blick.Id):
                return v
    v = doc.Views.ActiveView
    if v is None or isinstance(v, Rhino.Display.RhinoPageView):
        return next(iter(doc.Views.GetStandardRhinoViews()))
    return v


def _maus_gedrueckt():
    """Ist gerade eine Maustaste (bzw. der Stift) gedrueckt?"""
    try:
        import Eto.Forms as ef
        return int(ef.Mouse.Buttons) != 0
    except Exception:
        return False


def status(text=None):
    """Kurzer Zustandstext fuer das Fenster."""
    st = _zustand()
    if text is not None:
        st["status"] = text; st["status_zeit"] = time.time()
    return st.get("status", "")


# --- Stapel: Striche, die gezeichnet, aber noch nicht gedeutet sind (leben nur im Speicher und als Ueberlagerung im Bild)
def strich_dazu(doc, vp, px, farbe):
    st = _zustand(); meld = []
    b = st.get("stapel")
    if b and b["striche"] and not b["blick"].gleich(vp):
        meld = stapel_auswerten(doc)             # anderer Blick: erst das Bisherige deuten
        b = None
    if not st.get("stapel"):
        st["stapel"] = {"blick": Blick(vp, doc), "striche": []}
    st["stapel"]["striche"].append({"px": [(float(x), float(y)) for x, y in px], "farbe": farbe})
    st["stapel"]["zeit"] = time.time()
    st.setdefault("verlauf", []).append(("strich",))
    return meld


def stapel_offen():
    b = _zustand().get("stapel")
    return len(b["striche"]) if b else 0


def stapel_auswerten(doc):
    st = _zustand(); b = st.get("stapel")
    st["stapel"] = None
    st["verlauf"] = [e for e in st.get("verlauf", []) if e[0] != "strich"]
    if not b or not b["striche"]:
        return []
    status("Deute %d Strich%s …" % (len(b["striche"]), "" if len(b["striche"]) == 1 else "e"))
    try:
        meld = auswerten(doc, striche=b["striche"], blick=b["blick"])
    except Exception as ex:
        import traceback
        Rhino.RhinoApp.WriteLine(traceback.format_exc())
        # Die Striche nicht verlieren: zurueck in den Stapel, aber nicht sofort wieder deuten (sonst Fehler im Kreis)
        b["zeit"] = time.time() + 3600
        st["stapel"] = b
        status("Fehler beim Deuten: %s – Striche bleiben stehen (Enter = noch einmal, Esc = verwerfen)" % ex)
        return ["Fehler beim Deuten: %s" % ex]
    return meld


def stapel_weg(doc):
    st = _zustand()
    n = stapel_offen()
    st["stapel"] = None; st["live"] = None
    st["verlauf"] = [e for e in st.get("verlauf", []) if e[0] != "strich"]
    doc.Views.Redraw()
    return n


# --- Ueberlagerung: offene Striche dick und immer im Vordergrund zeichnen
def _zeichne(sender, e):
    try:
        _zeichne_vorschau(e)
    except Exception:
        pass
    try:
        st = _zustand()
        vid = str(e.Viewport.Id)
        linien = []                            # (Bildpunkte, Farbe, Massstab): der Massstab gleicht Bildaufnahmen in anderer Groesse aus
        b = st.get("stapel")
        if b and b["striche"] and b["blick"].schluessel[:7] == _blick_schluessel(e.Viewport)[:7]:
            f = e.Viewport.Size.Width / float(max(b["blick"].Size.Width, 1))
            linien += [(s["px"], s["farbe"], f) for s in b["striche"]]
        live = st.get("live")
        if live and (live["vid"] == vid or live.get("ueberall")):
            linien.append((live["px"], live["farbe"], e.Viewport.Size.Width / float(live.get("breite") or e.Viewport.Size.Width)))
        for px, farbe, f in linien:
            dicke = float(st.get("dicke", 5.0)) * max(0.5, f)
            c = STIFTE.get(farbe, STIFTE["rot"])
            col = System.Drawing.Color.FromArgb(c[0], c[1], c[2])
            if len(px) == 1:
                px = [px[0], (px[0][0] + 1, px[0][1] + 1)]
            a = px[0]
            for q in px[1:]:
                if abs(q[0] - a[0]) + abs(q[1] - a[1]) < 1.5 and q is not px[-1]:
                    continue
                e.Display.Draw2dLine(System.Drawing.PointF(a[0] * f, a[1] * f), System.Drawing.PointF(q[0] * f, q[1] * f), col, dicke)
                a = q
    except Exception:
        pass


def ueberlagerung_an():
    import scriptcontext as sc
    alt = sc.sticky.get("rotstift_overlay")
    if alt is not None:
        for ereignis, h in zip(("DrawForeground", "PostDrawObjects"), alt if isinstance(alt, tuple) else (alt,)):
            try:
                if ereignis == "DrawForeground":
                    Rhino.Display.DisplayPipeline.DrawForeground -= h
                else:
                    Rhino.Display.DisplayPipeline.PostDrawObjects -= h
            except Exception:
                pass
    h1 = System.EventHandler[Rhino.Display.DrawEventArgs](_zeichne)
    h2 = System.EventHandler[Rhino.Display.DrawEventArgs](_zeichne_flaechen)
    Rhino.Display.DisplayPipeline.DrawForeground += h1
    Rhino.Display.DisplayPipeline.PostDrawObjects += h2
    sc.sticky["rotstift_overlay"] = (h1, h2)
    try:
        _vs(Rhino.RhinoDoc.ActiveDoc)             # offene Vorschlaege aus der Datei wieder sichtbar machen
    except Exception:
        pass


# --- Verlauf: ein Rueckgaengig fuer alles, was Rotstift tut
def _merken(*eintrag):
    v = _zustand().setdefault("verlauf", [])
    v.append(tuple(eintrag))
    del v[:-60]


def rueckgaengig(doc):
    """Einen Schritt zurueck: letzter Strich, letzte Deutung, letztes Verwerfen, letzter Wechsel, zuletzt Gebautes."""
    st = _zustand(); verlauf = st.setdefault("verlauf", [])
    while verlauf:
        e = verlauf.pop()
        if e[0] == "strich":
            b = st.get("stapel")
            if b and b["striche"]:
                b["striche"].pop(); b["zeit"] = time.time()
                if not b["striche"]:
                    st["stapel"] = None              # sonst bliebe der alte Blick haengen und der naechste Strich wuerde falsch gedeutet
                doc.Views.Redraw()
                return ["letzter Strich entfernt"]
        elif e[0] == "stapel":
            d = laden(doc); ids = [v["id"] for v in d["liste"] if v["id"] in e[1] and v["status"] == "offen"]
            if ids:
                verwerfen(doc, ids, _verlauf=False)
                return ["Deutung zurückgenommen: " + ", ".join(ids)]
        elif e[0] == "verworfen":
            n = wiederherstellen(doc, e[1])
            if n:
                return ["wiederhergestellt: " + ", ".join(n)]
        elif e[0] == "anders":
            kfg = konfig(doc); d = laden(doc)
            for v in d["liste"]:
                if v["id"] == e[1] and v["status"] == "offen":
                    v["art"] = e[2]; v["alternativen"] = list(e[3]); _vorschau(doc, v, kfg)
                    speichern(doc, d); doc.Views.Redraw()
                    return ["%s wieder: %s" % (v["id"], _titel(v))]
        elif e[0] == "mass":
            kfg = konfig(doc); d = laden(doc)
            for v in d["liste"]:
                if v["id"] == e[1] and v["status"] == "offen":
                    v["geo"] = e[2]; _vorschau(doc, v, kfg)
                    speichern(doc, d); doc.Views.Redraw()
                    return ["%s wieder: %s" % (v["id"], _titel(v))]
        elif e[0] == "gebaut":
            return zurueck(doc, list(e[1]), _verlauf=False)
    return ["nichts mehr zum Zurücknehmen"]


def wiederherstellen(doc, ids):
    kfg = konfig(doc); d = laden(doc); n = []
    for v in d["liste"]:
        if v["id"] in ids and v["status"] == "verworfen":
            v["status"] = "offen"; _vorschau(doc, v, kfg); n.append(v["id"])
    speichern(doc, d); doc.Views.Redraw()
    return n


def alles_loeschen(doc):
    """Offene Striche und alle offenen Vorschauen weg (mit Rückgängig wiederholbar)."""
    n = stapel_weg(doc)
    d = laden(doc); _abgleich(doc, d)
    ids = [v["id"] for v in _offene(d)]
    if ids:
        verwerfen(doc, ids)
    status("Alles gelöscht")
    return ["gelöscht: %d Strich(e), %d Vorschau(en)" % (n, len(ids))]


# --- Aktionen aus dem Fenster: laufen im Stift (falls er an ist), sonst im Leerlauf des Fensters
def aktion_einreihen(name, arg=None):
    _zustand().setdefault("aktionen", []).append((name, arg))


def aktion(doc, name, arg=None):
    """Eine Aktion ausfuehren. Rueckgabe: Meldungszeilen."""
    st = _zustand()
    if name == "farbe":
        st["farbe"] = arg
        return []
    if name == "rueck":
        return rueckgaengig(doc)
    if name == "loeschen":
        return alles_loeschen(doc)
    if name == "lesen":
        return stapel_auswerten(doc)
    if name == "bauen":
        return annehmen(doc, arg or None)
    if name == "anders":
        return anders(doc, arg or None)
    if name == "anders_art":
        return anders(doc, [arg[0]], arg[1])
    if name == "verwerfen":
        return verwerfen(doc, arg or None)
    if name == "zurueck":
        return zurueck(doc, arg or None)
    if name == "ifc":
        return ifc_export(doc)
    if name == "ki":
        return ki_start(doc, arg)
    if name == "ki_abbruch":
        import rs_ki
        return ["KI abgebrochen"] if rs_ki.abbrechen() else ["Es läuft keine KI-Anfrage"]
    if name == "senden":
        return sagen(doc, arg[0], arg[1] or None)
    if name == "waehlen":
        waehlen(doc, arg or [])
        return []
    if name == "mass":
        return parameter_setzen(doc, arg[0], arg[1], arg[2])
    if name == "ansicht":
        return ansicht_zurueck(doc, arg)
    return []


def _kamera(blick):
    """Kamera beim Zeichnen, damit sich der Blick spaeter wiederherstellen laesst."""
    try:
        lens = blick.info.Camera35mmLensLength
    except Exception:
        lens = 0.0
    P = lambda q: [round(q.X, 1), round(q.Y, 1), round(q.Z, 1)]
    return {"ansicht": blick.Name, "ort": P(blick.CameraLocation), "ziel": P(blick.CameraTarget),
            "linse": round(lens, 2), "perspektive": blick.IsPerspectiveProjection}


def ansicht_zurueck(doc, rid):
    """Die Kamera so stellen wie beim Zeichnen des Vorschlags (Doppelklick in der Liste)."""
    v = next((x for x in laden(doc)["liste"] if x["id"] == rid), None)
    k = (v or {}).get("kamera")
    if not k:
        return ["%s: kein gespeicherter Blick (vor dieser Fassung gezeichnet)" % rid]
    view = next((x for x in doc.Views.GetStandardRhinoViews() if x.ActiveViewport.Name == k["ansicht"]), None) or doc.Views.ActiveView
    vp = view.ActiveViewport
    if bool(vp.IsPerspectiveProjection) != bool(k["perspektive"]):
        view = next((x for x in doc.Views.GetStandardRhinoViews() if bool(x.ActiveViewport.IsPerspectiveProjection) == bool(k["perspektive"])), view)
        vp = view.ActiveViewport
    if k.get("linse") and vp.IsPerspectiveProjection:
        vp.Camera35mmLensLength = k["linse"]
    vp.SetCameraLocations(Point3d(*k["ziel"]), Point3d(*k["ort"]))
    doc.Views.ActiveView = view
    view.Redraw()
    status("Blick von %s wiederhergestellt" % rid)
    return []


def aenderungen_text(doc):
    """Alle Vorschlaege als Text (gebaut, offen, zurueckgenommen) – fuer Protokoll, Abgabe oder Mail."""
    d = laden(doc)
    name = os.path.basename(doc.Path) if doc.Path else "Modell ohne Namen"
    gruppen = (("Gebaut", ("gebaut",)), ("Offen – noch nicht gebaut", ("offen",)), ("Zurückgenommen oder verworfen", ("zurueckgenommen", "verworfen")))
    zeilen = ["Rotstift – Änderungen in %s (Stand %s)" % (name, time.strftime("%d.%m.%Y %H:%M")), ""]
    for titel, stati in gruppen:
        teil = [v for v in d["liste"] if v.get("status") in stati]
        if not teil:
            continue
        zeilen.append("%s (%d)" % (titel, len(teil)))
        for v in teil:
            zeilen.append("  %-5s %s  %s" % (v["id"], v.get("zeit", ""), _titel(v)))
        zeilen.append("")
    if len(zeilen) == 2:
        zeilen.append("Noch nichts gezeichnet.")
    return "\n".join(zeilen).rstrip() + "\n"


def waehlen(doc, ids):
    """Vorschau-Objekte der genannten Vorschlaege in Rhino auswaehlen (Zeile im Fenster angeklickt)."""
    _zustand()["gewaehlt"] = list(ids)
    doc.Views.Redraw()


def stift(doc, farbe=None):
    """Der Stift (Befehl Rotstift): im Modell zeichnen."""
    import rs_stift
    return rs_stift.lauf(doc, farbe)


def stift_blau(doc):
    return stift(doc, "blau")


def stift_gruen(doc):
    return stift(doc, "grün")


def stift_orange(doc):
    return stift(doc, "orange")


# ------------------------------------------------------------------------------------------------ Deuten
def _raster(v, r=10.0):
    return round(v / r) * r


def _rasterwinkel(waende):
    if not waende:
        return 0.0
    z = max(waende, key=lambda w: _achse(w)["s1"] - _achse(w)["s0"])
    return _achse(z)["winkel"]


def _hoehe(waende, kfg):
    if kfg["wand_hoehe"] > 0 or not waende:
        return kfg["wand_hoehe"] or 2750.0
    h = sorted(z["bb"].Max.Z - kfg["boden_z"] for z in waende)
    return round(h[len(h) // 2])


def _drehen(pts, w):
    c, s = math.cos(w), math.sin(w)
    return [(x * c - y * s, x * s + y * c) for x, y in pts]


def _grundriss(tr):
    """Grundrisspunkte eines Strichs: liegt er auf einer Wand, zaehlt die Stelle auf der Wand, sonst der Bodenpunkt.
    (Wer in der Perspektive ueber eine Wandkrone zeichnet, meint die Wand - nicht den Boden weit dahinter.)"""
    return _grundriss_teile(tr)[0]


def _grundriss_teile(tr):
    """(Bodenpunkte der freien Strichteile, Wand am Strichanfang, Wand am Strichende).
    Strichteile, die auf einer Wand liegen, zaehlen nicht als Weg: in der Perspektive liegt der Treffer auf der Wand
    seitlich versetzt und gaebe einen Knick. Sie sagen aber, an welche Wand der Strich anschliessen soll."""
    istwand = lambda t: t["z"] is not None and t["z"]["rolle"] in ("wand", "glas")
    frei = [(t["boden"][0], t["boden"][1]) for t in tr if not istwand(t) and t["boden"]]
    n = len(tr)
    anfang = ende = None
    i = 0
    while i < n and istwand(tr[i]):
        anfang = tr[i]["z"]; i += 1
    j = n - 1
    while j >= 0 and istwand(tr[j]):
        ende = ende or tr[j]["z"]; j -= 1
    if len(frei) < 2:                            # ganz auf Waenden gezeichnet (z. B. im Grundriss ueber die Wandkrone)
        frei = [(t["p"].X, t["p"].Y) if istwand(t) and t["p"] is not None else (t["boden"][0], t["boden"][1])
                for t in tr if (istwand(t) and t["p"] is not None) or t["boden"]]
    return frei, anfang, ende


def _wandabstand(p, z):
    ax = _achse(z)
    s, t = _st(ax, p[0], p[1])
    return math.hypot(max(0.0, ax["s0"] - s, s - ax["s1"]), max(0.0, abs(t) - ax["dicke"] / 2.0))


def _naechste_wand(p, waende, weit):
    best = None
    for z in waende:
        ab = _wandabstand(p, z)
        if ab <= weit and (best is None or ab < best[0]):
            best = (ab, z)
    return best[1] if best else None


def _schnitt_wandflaeche(a, b, z):
    """Schnitte der Geraden a->b mit den beiden Laengsflaechen der Wand z: [(u, Punkt)], u = 0 bei a, u = 1 bei b."""
    ax = _achse(z)
    dx, dy = ax["d"]; nx, ny = -dy, dx
    halb = ax["dicke"] / 2.0
    sa, ta = _st(ax, a[0], a[1]); sb, tb = _st(ax, b[0], b[1])
    out = []
    if abs(tb - ta) < 1e-6:
        return out
    for seite in (halb, -halb):
        u = (seite - ta) / (tb - ta)
        s = sa + (sb - sa) * u
        if ax["s0"] - 60.0 <= s <= ax["s1"] + 60.0:
            out.append((u, (ax["o"][0] + dx * s + nx * seite, ax["o"][1] + dy * s + ny * seite)))
    return out


def _ende_an_wand(a, b, waende, weit=900.0):
    """Das Ende b der Strecke a->b sauber an die erste Wandflaeche in Strichrichtung legen:
    kuerzen, wenn b in oder knapp hinter der Wand liegt; verlaengern, wenn bis `weit` eine Wand kommt.
    Die Richtung der Strecke bleibt dabei erhalten. Rueckgabe: (Punkt, Wand oder None)."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L < 1.0:
        return b, None
    best = None
    rx, ry = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    for z in waende:
        if z is None:
            continue
        g = z["geo"]
        treffer = []
        if isinstance(g, Brep):
            # waagerechter Strahl knapp ueber dem Boden gegen den echten Wandkoerper: stimmt fuer jede Wandform
            # (auch verwinkelte Aussenwaende); auf 30 cm Hoehe, damit Fensteroeffnungen nicht durchlassen
            h = z["bb"].Min.Z + min(300.0, max(50.0, (z["bb"].Max.Z - z["bb"].Min.Z) * 0.2))
            start = Point3d(a[0], a[1], h); richt = Vector3d(rx, ry, 0)
            ok, _iv = Intersection.LineBox(Line(start, start + richt * (L + weit + 10.0)), z["bb"], 1.0)
            if not ok:
                continue
            try:
                hits = Intersection.RayShoot(Ray3d(start, richt), [g], 1)
            except Exception:
                hits = None
            if hits is not None and len(hits):
                p = hits[0]
                treffer.append((start.DistanceTo(p) / L, (p.X, p.Y), 400.0))
        else:
            treffer = [(u, p, _achse(z)["dicke"]) for u, p in _schnitt_wandflaeche(a, b, z)]
        for u, p, dicke in treffer:
            d = (u - 1.0) * L                     # > 0 verlaengern, < 0 kuerzen
            if u > 0.15 and -(min(dicke, 600.0) + 350.0) <= d <= weit:
                if best is None or u < best[0]:
                    best = (u, p, z)
    return (best[1], best[2]) if best else (b, None)


def _winkel_gleich(a, b, tol=1e-6):
    return abs(((a - b + 180.0) % 360.0) - 180.0) < tol


def _wand_neu(tr, zl, kfg, geschlossen=False):
    """Aus einem Freihandstrich eine brauchbare Wandachse machen:
    rechtwinklig zur naechsten Wand (nicht zu einem Weltraster), Laengen auf 5 cm, Zittern an den Ecken entfernt,
    Anfang und Ende buendig an die Wandflaechen gelegt bzw. bis zur naechsten Wand verlaengert."""
    pts, wand_a, wand_e = _grundriss_teile(tr)
    if len(pts) < 2:
        return None
    waende = [z for z in zl if z["rolle"] == "wand"]
    anschluss = [z for z in zl if z["rolle"] in ("wand", "glas")]
    ref = (wand_a if wand_a is not None and wand_a["rolle"] == "wand" else None) \
        or (wand_e if wand_e is not None and wand_e["rolle"] == "wand" else None) \
        or _naechste_wand(pts[0], waende, 2500.0) or _naechste_wand(pts[-1], waende, 2500.0) \
        or _naechste_wand(pts[len(pts) // 2], waende, 6000.0)
    w = _achse(ref)["winkel"] if ref else _rasterwinkel(waende)
    hoehe = _hoehe(waende, kfg)
    if ref is not None and kfg["wand_hoehe"] <= 0:
        hoehe = round(ref["bb"].Max.Z - kfg["boden_z"])
    merke = (kfg.get("merke") or {}).get("wand") or {}
    dicke = merke.get("dicke", kfg["wand_dicke"]); hoehe = merke.get("hoehe", hoehe)
    q = _drehen(pts, -w)
    if geschlossen:                            # Schleife -> Rechteck, parallel zur naechsten Wand
        x0, x1 = min(p[0] for p in q), max(p[0] for p in q)
        y0, y1 = min(p[1] for p in q), max(p[1] for p in q)
        b, t = _raster(x1 - x0, 50.0), _raster(y1 - y0, 50.0)
        if b < 300 or t < 300:
            return None
        ecken = [(x0, y0), (x0 + b, y0), (x0 + b, y0 + t), (x0, y0 + t)]
        return {"punkte": [[round(x), round(y)] for x, y in _drehen(ecken, w)], "dicke": dicke, "hoehe": hoehe}
    q = geste.dp(q, 180.0)
    # Strecken: Richtung auf 0/90/180/270 Grad fangen (Schraeges bleibt schraeg), gleiche Richtungen zusammenfassen
    stuecke = []
    for i in range(len(q) - 1):
        dx, dy = q[i + 1][0] - q[i][0], q[i + 1][1] - q[i][1]
        L = math.hypot(dx, dy)
        if L < 1.0:
            continue
        a = math.degrees(math.atan2(dy, dx)) % 360.0
        nah = (round(a / 90.0) * 90.0) % 360.0
        if abs(((a - nah + 180.0) % 360.0) - 180.0) <= 22.0:
            a = nah
        if stuecke and _winkel_gleich(a, stuecke[-1][0]):
            stuecke[-1][1] += L
        else:
            stuecke.append([a, L])
    # Zittern: sehr kurze Stuecke fallen weg, was danach gleich laeuft, waechst wieder zusammen
    if len(stuecke) > 1:
        lang = [s for s in stuecke if s[1] >= 350.0] or [max(stuecke, key=lambda s: s[1])]
        stuecke = []
        for a, L in lang:
            if stuecke and _winkel_gleich(a, stuecke[-1][0]):
                stuecke[-1][1] += L
            else:
                stuecke.append([a, L])
    if not stuecke:
        return None
    p = [q[0]]
    for a, L in stuecke:
        L = max(50.0, _raster(L, 50.0))
        p.append((p[-1][0] + L * math.cos(math.radians(a)), p[-1][1] + L * math.sin(math.radians(a))))
    pts = [list(x) for x in _drehen(p, w)]
    an = []
    # begann oder endete der Strich sichtbar auf einer Wand, wird genau an diese angeschlossen (auch ueber mehr als 90 cm)
    e0, w0 = _ende_an_wand(pts[1], pts[0], [wand_a], 6000.0) if wand_a is not None else (pts[0], None)
    if w0 is None:
        e0, w0 = _ende_an_wand(pts[1], pts[0], anschluss)
    pts[0] = list(e0)
    e1, w1 = _ende_an_wand(pts[-2], pts[-1], [wand_e], 6000.0) if wand_e is not None else (pts[-1], None)
    if w1 is None:
        e1, w1 = _ende_an_wand(pts[-2], pts[-1], anschluss)
    pts[-1] = list(e1)
    for z in (w0, w1):
        if z is not None:
            an.append(z["id"])
    # liegt der Anfang auf einer Wand, die Wand entlang auf 5 cm vom Wandanfang einrasten (ganze Achse verschieben)
    if w0 is not None and len(pts) >= 2:
        ax = _achse(w0)
        s, _t = _st(ax, pts[0][0], pts[0][1])
        ds = _raster(s - ax["s0"], 50.0) - (s - ax["s0"])
        if abs(ds) > 0.5 and w1 is None:
            for pt in pts:
                pt[0] += ax["d"][0] * ds; pt[1] += ax["d"][1] * ds
    pts = [[round(x), round(y)] for x, y in pts]
    lang = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
    if lang < 300:
        return None
    return {"punkte": pts, "dicke": dicke, "hoehe": hoehe, "anschluss": an}


def _oeffnung(z, s_mitte, breite, ax=None):
    ax = ax or _achse(z)
    a = max(ax["s0"], s_mitte - breite / 2.0); b = min(ax["s1"], a + breite); a = max(ax["s0"], b - breite)
    return _wandgeo(z, _raster(a), _raster(b), ax)


def _sonst_in_schleife(blick, poly, schon):
    """Alles Uebrige mit IFC-Klasse (Tueren, Fenster, Stuetzen ...), dessen Mitte in der Schleife liegt. Fuer 'Raum verschieben'."""
    out = []
    try:
        doc = Rhino.RhinoDoc.ActiveDoc
        s = Rhino.DocObjects.ObjectEnumeratorSettings()
        s.NormalObjects = True; s.LockedObjects = False; s.HiddenObjects = False
        for o in doc.Objects.GetObjectList(s):
            if str(o.Id) in schon or not o.Attributes.GetUserString("IfcClass"):
                continue
            if not doc.Layers[o.Attributes.LayerIndex].IsVisible:
                continue
            bb = o.Geometry.GetBoundingBox(True)
            if not bb.IsValid:
                continue
            m = blick.WorldToClient(bb.Center)
            if geste.innen((m.X, m.Y), poly):
                out.append({"id": str(o.Id), "name": o.Attributes.GetUserString("IfcName") or o.Attributes.Name or "", "rolle": "bauteil",
                            "kennung": o.Attributes.GetUserString("ps.id") or ""})
            if len(out) >= 400:
                break
    except Exception:
        pass
    return out


def _deuten(g, S, zl, zmap, vp, kfg):
    """Eine Geste -> Liste von Vorschlaegen (ohne Kennung)."""
    form = g["form"]
    tr = []
    if form == "pfeil":
        s = S[g["schaft_idx"]]
        k = min(range(len(s["px"])), key=lambda i: geste._d(s["px"][i], g["spitze"]))
        k0 = min(range(len(s["px"])), key=lambda i: geste._d(s["px"][i], g["start"]))
        tr = s["tr"][min(k, k0): max(k, k0) + 1]
        if k < k0:
            tr = list(reversed(tr))
    else:
        for i in g["idx"]:
            tr += S[i]["tr"]
    n = float(len(tr) or 1)
    cnt = collections.Counter(t["z"]["id"] for t in tr if t["z"])
    wandartig = [(zmap[i], c) for i, c in cnt.most_common() if zmap[i]["rolle"] in ("wand", "glas")]
    moebel = [(zmap[i], c) for i, c in cnt.most_common() if zmap[i]["rolle"] == "moebel"]
    von_oben = (not vp.IsPerspectiveProjection) and abs(vp.CameraDirection.Z) > 0.95 * vp.CameraDirection.Length
    Z = lambda z: dict({"id": z["id"], "name": z["name"], "rolle": z["rolle"], "kennung": z["kennung"]},
                       **({"gh": z["gh"]} if z.get("gh") else {}))
    # Schwarzer Stift: keine Bauregel, sondern eine saubere Kurve zum Weitermodellieren
    if g["idx"] and all(S[i]["farbe"] == "schwarz" for i in g["idx"]):
        return [_kurve_vorschlag(g, S, kfg)]
    # Strich auf Grasshopper-Geometrie: keine Bauregel, sondern Hinweis fuer die KI, welche Komponente gemeint ist
    gh = [(zmap[i], c) for i, c in cnt.most_common() if zmap[i]["rolle"] == "gh"]
    if gh and sum(c for _z, c in gh) >= 0.3 * n and form != "schrift":
        komps = []
        for z, _c in gh:
            if z["gh"]["komponente"] not in [k["gh"]["komponente"] for k in komps]:
                komps.append(z)
        bb = BoundingBox.Empty
        for z, _c in gh[:20]:
            bb.Union(z["bb"])
        pts = [t["p"] for t in tr if t["z"] and t["z"]["rolle"] == "gh"]
        m = pts[len(pts) // 2]
        return [{"art": "gh", "alternativen": [], "ziele": [Z(z) for z in komps[:6]], "sicher": 0.0,
                 "text": "Grasshopper: " + ", ".join("%s (%s)" % (z["name"], z["gh"]["ausgang"]) for z in komps[:3]),
                 "geo": {"ort": [round(m.X), round(m.Y), round(m.Z)],
                         "rahmen": [[bb.Min.X, bb.Min.Y, bb.Min.Z], [bb.Max.X, bb.Max.Y, bb.Max.Z]]}}]
    notiz = lambda warum: [{"art": "notiz", "alternativen": [], "geo": {}, "ziele": [Z(zmap[i]) for i, _c in cnt.most_common(4)],
                            "sicher": 0.0, "text": warum}]

    achsen = {}

    def achse(z):
        if z["id"] not in achsen:
            ax = _achse(z)
            if ax["dicke"] > 450 and isinstance(z["geo"], Brep) and z["geo"].IsSolid:
                rw = _rasterwinkel([w for w in zl if w["rolle"] == "wand"])
                ax = _achse_lokal(z, [t["p"] for t in tr if t["z"] is z], rw) or ax
            achsen[z["id"]] = ax
        return achsen[z["id"]]

    def auf_wand(z):
        ax = achse(z)
        return [_st(ax, t["p"].X, t["p"].Y)[0] for t in tr if t["z"] is z]

    if form in ("kritzel", "kreuz"):
        out = []
        # Was unter der Mitte der Geste liegt, ist gemeint (ein Kreuz auf einem Tisch streift oft auch die Wand dahinter)
        try:
            ma, mr = _strahl_px(vp, g["mitte"][0], g["mitte"][1])
            mh = _schuss(ma, mr, [z for z in zl if z["rolle"] != "glas"], vp.clips) or _schuss(ma, mr, zl, vp.clips)
            mitte_z = mh[2] if mh else None
        except Exception:
            mitte_z = None
        if mitte_z is not None and mitte_z["rolle"] == "moebel" and cnt.get(mitte_z["id"], 0) >= 0.15 * n:
            m = [mitte_z] + [z for z, c in moebel if z is not mitte_z and c >= 0.3 * n]
            return [{"art": "moebel_weg", "alternativen": ["notiz"], "geo": {}, "ziele": [Z(z) for z in m], "sicher": 0.8}]
        for nr, (z, c) in enumerate(wandartig):
            if c < max(3, (0.15 if nr == 0 else 0.3) * n):      # weitere Waende nur, wenn sie deutlich mitgetroffen sind
                continue
            ax = achse(z); s = auf_wand(z)
            a, b = min(s), max(s)
            if b - a < 300:
                m = (a + b) / 2.0; a, b = m - 150, m + 150
            einfach = ax is _achse(z)          # verwinkelte Koerper nie als Ganzes abbrechen
            ganz = einfach and (b - a) >= 0.4 * (ax["s1"] - ax["s0"])
            arten = ["abbruch_ganz", "abbruch", "tuer", "fenster"] if ganz else ["abbruch", "tuer", "fenster"] + (["abbruch_ganz"] if einfach else [])
            out.append({"art": arten[0], "alternativen": arten[1:] + ["notiz"], "geo": _wandgeo(z, _raster(a), _raster(b), ax),
                        "ziele": [Z(z)], "sicher": 0.8})
        if out:
            return out
        m = [z for z, c in moebel if c >= max(3, 0.2 * n)]
        if m:
            return [{"art": "moebel_weg", "alternativen": ["notiz"], "geo": {}, "ziele": [Z(z) for z in m], "sicher": 0.8}]
        return notiz("Gekritzel ohne Bauteil darunter (vielleicht Schrift)")

    if form == "linie":
        if wandartig:
            z, c = wandartig[0]
            s = auf_wand(z); a, b = min(s), max(s)
            if c >= 0.5 * n and b - a >= 400:
                zs = [t["p"].Z for t in tr if t["z"] is z]
                geo = _wandgeo(z, _raster(a), _raster(b), achse(z))
                if not von_oben and min(zs) - geo["z0"] > 500:
                    if max(zs) - min(zs) > 300:
                        geo["oz"] = [_raster(min(zs), 50), _raster(max(zs), 50)]
                    arten = ["fenster", "tuer", "abbruch"]
                else:
                    arten = ["tuer", "fenster", "abbruch"] if b - a <= 1500 else ["fenster", "abbruch", "tuer"]
                return [{"art": arten[0], "alternativen": arten[1:] + ["notiz"], "geo": geo, "ziele": [Z(z)], "sicher": 0.6}]
            plan = _grundriss(tr)
            weit = math.hypot(plan[-1][0] - plan[0][0], plan[-1][1] - plan[0][1]) if len(plan) >= 2 else 0.0
            quer = tr[0]["z"] is not z and tr[-1]["z"] is not z and c >= 2 and weit <= 2500.0   # kurzer Strich quer durch die Wand
            if c >= 0.5 * n or quer:
                geo = _oeffnung(z, sum(s) / len(s), kfg["tuer"][0], achse(z))
                return [{"art": "tuer", "alternativen": ["fenster", "notiz"], "geo": geo, "ziele": [Z(z)], "sicher": 0.6}]
        mb = [z for z, c in moebel if c >= 0.5 * n]
        if mb:                                   # ein Strich quer ueber ein Moebel streicht es durch
            return [{"art": "moebel_weg", "alternativen": ["notiz"], "geo": {}, "ziele": [Z(z) for z in mb], "sicher": 0.5,
                     "text": "durchgestrichen"}]
        geo = _wand_neu(tr, zl, kfg)
        if geo:
            return [{"art": "wand_neu", "alternativen": ["weg", "notiz"], "geo": geo, "ziele": [], "sicher": 0.7}]
        return notiz("Linie ohne Bezug")

    if form == "polylinie":
        if wandartig and wandartig[0][1] >= 0.6 * n:
            return notiz("Linienzug auf einer Wand")
        geo = _wand_neu(tr, zl, kfg)
        if geo:
            return [{"art": "wand_neu", "alternativen": ["weg", "notiz"], "geo": geo, "ziele": [], "sicher": 0.6}]
        return notiz("Linienzug ohne Bezug")

    if form == "schleife":
        poly = g["poly"]
        drin = []
        for z in zl:
            if z["rolle"] != "moebel":
                continue
            m = vp.WorldToClient(z["bb"].Center)
            if geste.innen((m.X, m.Y), poly):
                drin.append(z)
        # Ganzer Raum umkreist: Waende (und Glas), deren Mitte in der Schleife liegt, gehoeren dazu - samt allem, was darin steht
        waende_drin = []
        for z in zl:
            if z["rolle"] in ("wand", "glas"):
                c = z["bb"].Center
                m = vp.WorldToClient(Point3d(c.X, c.Y, z["bb"].Min.Z))      # Fusspunkt: die Schleife liegt auf dem Boden
                if geste.innen((m.X, m.Y), poly):
                    waende_drin.append(z)
        if len(waende_drin) >= 2:
            ziele_raum = [Z(z) for z in waende_drin + drin] + _sonst_in_schleife(vp, poly, set(z["id"] for z in zl))
            return [{"art": "notiz", "alternativen": ["moebel_weg"], "geo": {}, "ziele": ziele_raum, "sicher": 0.3,
                     "text": "Raum umkreist (%d Wände, %d weitere Teile) – Pfeil zeichnen = verschieben" % (len(waende_drin), len(ziele_raum) - len(waende_drin)),
                     "_schleife": poly, "_raum": True}]
        if drin:
            return [{"art": "notiz", "alternativen": ["moebel_weg"], "geo": {}, "ziele": [Z(z) for z in drin], "sicher": 0.3,
                     "text": "%d Möbel umkreist - was soll damit geschehen?" % len(drin), "_schleife": poly}]
        geo = _wand_neu(tr, zl, kfg, geschlossen=True)
        if geo and len(geo["punkte"]) >= 3:
            return [{"art": "zone", "alternativen": ["raum", "notiz"], "geo": geo, "ziele": [], "sicher": 0.5}]
        return notiz("Schleife ohne Bezug")

    if form == "pfeil":
        a = tr[0]; e = tr[-1]
        if a["z"] and a["z"]["rolle"] == "moebel" and e["boden"]:
            z = a["z"]; m = z["bb"].Center
            return [{"art": "verschieben", "alternativen": ["notiz"], "ziele": [Z(z)], "sicher": 0.7,
                     "geo": {"vektor": [round(e["boden"][0] - m.X), round(e["boden"][1] - m.Y)]}}]
        # Pfeil auf einer Wand senkrecht nach oben oder unten: die Wand bis dorthin hoeher ziehen oder kappen
        if a["z"] and a["z"]["rolle"] == "wand" and a["p"] is not None and not von_oben:
            dx, dy = g["spitze"][0] - g["start"][0], g["spitze"][1] - g["start"][1]
            if abs(dy) > 1.6 * abs(dx) and abs(dy) > 25:
                z = a["z"]; ax = _achse(z)
                ziel_z = _hoehe_aus_pfeil(vp, a["p"], g["spitze"])
                if ziel_z is not None:
                    z1n = _raster(ziel_z, 50)
                    art = "aufstocken" if dy < 0 and z1n >= ax["z1"] + 200 else (
                        "kappen" if dy > 0 and z1n <= ax["z1"] - 200 else None)
                    if art == "kappen":
                        z1n = max(z1n, _raster(ax["z0"] + 300, 50))
                    if art:
                        geo = _wandgeo(z, ax["s0"], ax["s1"], ax); geo["z1_neu"] = round(z1n)
                        return [{"art": art, "alternativen": ["notiz"], "geo": geo, "ziele": [Z(z)], "sicher": 0.7}]
        if wandartig:
            z = wandartig[0][0]; s = auf_wand(z)
            return [{"art": "tuer", "alternativen": ["notiz"], "geo": _oeffnung(z, sum(s) / len(s), kfg["tuer"][0], achse(z)),
                     "ziele": [Z(z)], "sicher": 0.6, "text": "Pfeil durch die Wand"}]
        b = [t["boden"] for t in tr if t["boden"]]
        if len(b) >= 2:
            pts = [[round(x), round(y)] for x, y in geste.dp(b, 300.0)]
            return [{"art": "weg", "alternativen": ["wand_neu", "notiz"], "ziele": [], "sicher": 0.5,
                     "geo": {"punkte": pts, "dicke": kfg["wand_dicke"], "hoehe": _hoehe([z for z in zl if z["rolle"] == "wand"], kfg)}}]
        return notiz("Pfeil ohne Bezug")

    return notiz("Handschrift" if form == "schrift" else "unklar")


def _hoehe_aus_pfeil(blick, p, spitze):
    """Hoehe, auf die der Pfeil zeigt: Punkt auf der Senkrechten durch den Startpunkt p, der dem Sehstrahl durch die
    Pfeilspitze am naechsten liegt."""
    a, r = _strahl_px(blick, spitze[0], spitze[1])
    senk = Rhino.Geometry.Line(p, p + Vector3d(0, 0, 1000.0))
    strahl = Rhino.Geometry.Line(a, a + r * 1.0e6)
    ok, ta, _tb = Rhino.Geometry.Intersect.Intersection.LineLine(senk, strahl)
    if not ok:
        return None
    return p.Z + ta * 1000.0


def _kurve_vorschlag(g, S, kfg):
    """Schwarze Striche -> eine Kurve je Strich, auf dem Modell (wo der Strich trifft) oder auf dem Boden."""
    teile = []
    for i in g["idx"]:
        pts = []
        for t in S[i]["tr"]:
            if t["p"] is not None:
                pts.append([round(t["p"].X, 1), round(t["p"].Y, 1), round(t["p"].Z, 1)])
            elif t["boden"]:
                pts.append([round(t["boden"][0], 1), round(t["boden"][1], 1), kfg["boden_z"]])
        if len(pts) >= 2:
            e = geste.einzel(S[i]["px"])
            teile.append({"punkte": pts, "form": e["form"], "scharf": e.get("scharf", 0)})
    return {"art": "kurve", "alternativen": ["notiz"], "geo": {"teile": teile}, "ziele": [], "sicher": 0.9}


def _kreis(pts):
    """Kreis durch die Punkte, wenn sie rund genug liegen (Abweichung < 12 % des Radius), sonst None."""
    ok, ebene = Plane.FitPlaneToPoints(pts)
    if ok != Rhino.Geometry.PlaneFitResult.Success:
        return None
    m = Point3d(sum(q.X for q in pts) / len(pts), sum(q.Y for q in pts) / len(pts), sum(q.Z for q in pts) / len(pts))
    ebene.Origin = ebene.ClosestPoint(m)
    rr = [ebene.ClosestPoint(q).DistanceTo(ebene.Origin) for q in pts]
    r = sum(rr) / len(rr)
    if r < 1 or max(abs(x - r) for x in rr) > 0.12 * r:
        return None
    return Rhino.Geometry.ArcCurve(Rhino.Geometry.Circle(ebene, r))


def kurven(v):
    """Die sauberen Kurven eines Kurven-Vorschlags: Linie, Kreis, Linienzug oder glatte Freiform."""
    out = []
    for t in v["geo"].get("teile", []):
        pts = [Point3d(*q) for q in t["punkte"]]
        if len(pts) < 2:
            continue
        L = sum(pts[i].DistanceTo(pts[i + 1]) for i in range(len(pts) - 1))
        form = t.get("form")
        if form == "linie" or pts[0].DistanceTo(pts[-1]) > 0.97 * L:
            out.append(Rhino.Geometry.LineCurve(pts[0], pts[-1]))
            continue
        if form == "schleife":
            k = _kreis(pts)
            if k is not None:
                out.append(k)
                continue
        pl = Rhino.Geometry.Polyline(pts)
        if form == "schleife":
            pl.Add(pts[0])
        if t.get("scharf", 0) >= 1 or form in ("kritzel", "pfeil"):
            pl.ReduceSegments(max(0.02 * L, 5.0))         # Ecken bleiben Ecken: Linienzug
            out.append(Rhino.Geometry.PolylineCurve(pl))
            continue
        n = max(4, min(14, int(L / 400.0) + 4))           # glatte Freiform durch wenige Stuetzpunkte
        schritt = max(1, len(pts) // n)
        stuetz = pts[::schritt]
        if form == "schleife":
            c = Rhino.Geometry.Curve.CreateInterpolatedCurve(stuetz, 3, Rhino.Geometry.CurveKnotStyle.ChordPeriodic)
        else:
            if stuetz[-1].DistanceTo(pts[-1]) > 1:
                stuetz.append(pts[-1])
            c = Rhino.Geometry.Curve.CreateInterpolatedCurve(stuetz, 3)
        out.append(c if c is not None else Rhino.Geometry.PolylineCurve(pl))
    return out


STIFTE = {"rot": (225, 20, 60), "blau": (30, 120, 220), "grün": (40, 150, 70), "orange": (240, 140, 0),
          "gelb": (240, 200, 0), "violett": (150, 60, 190), "schwarz": (20, 20, 20)}


def _farbname(r, g, b):
    return min(STIFTE, key=lambda k: (STIFTE[k][0] - r) ** 2 + (STIFTE[k][1] - g) ** 2 + (STIFTE[k][2] - b) ** 2)


def vorschau_ziele(doc):
    """Vorschaukoerper als Ziele: wer eine Vorschau durchstreicht, verwirft sie."""
    out = []
    for rid, d in _vs(doc).items():
        for i, g in enumerate(d["flaechen"]):
            out.append({"id": "vorschau:%s:%d" % (rid, i), "rolle": "vorschau", "rid": rid, "geo": g,
                        "bb": g.GetBoundingBox(True), "name": rid, "kennung": ""})
    return out


def _spur(blick, px, zl, zv, kfg):
    """Zu jedem Bildpunkt eines Strichs: was er im Modell trifft, wo er den Boden trifft, welche Vorschau davor liegt."""
    tr = []
    fest = [z for z in zl if z["rolle"] != "glas"]
    glas = [z for z in zl if z["rolle"] == "glas"]
    for x, y in px:
        a, r = _strahl_px(blick, x, y)
        # Durch Glas sieht man hindurch: steht dahinter ein Bauteil (Wand, Moebel), ist das gemeint.
        # Nur wenn hinter dem Glas nichts als Boden kommt, zaehlt das Glas selbst.
        h = _schuss(a, r, fest, blick.clips)
        if h is None and glas:
            h = _schuss(a, r, glas, blick.clips)
        hv = _schuss(a, r, zv, blick.clips) if zv else None
        v = hv[2]["rid"] if hv and (h is None or hv[0] <= h[0] + 150.0) else None
        tr.append({"p": h[1] if h else None, "z": h[2] if h else None, "boden": _boden(a, r, kfg["boden_z"]), "v": v})
    return tr


def _px_aus_kurve(blick, o):
    c = o.Geometry
    ts = c.DivideByCount(48, True) or []
    px = []
    for t in ts:
        s = blick.WorldToClient(c.PointAt(t))
        px.append((s.X, s.Y))
    return px


def _strichinfo(g, S):
    """Was die KI ueber die rohe Geste wissen muss: Farbe, Form, getroffene Bauteile, Punkte im Modell."""
    tr = []
    for i in g["idx"]:
        tr += S[i]["tr"]
    namen = collections.Counter("%s %s" % (t["z"]["kennung"], t["z"]["name"]) if t["z"] else "Boden" for t in tr)
    pts = [[round(t["p"].X), round(t["p"].Y), round(t["p"].Z)] if t["p"] else ([round(t["boden"][0]), round(t["boden"][1]), 0] if t["boden"] else None)
           for t in tr[::8]]
    return {"farbe": S[g["idx"][0]]["farbe"], "form": g["form"], "trifft": [k.strip() for k, _c in namen.most_common(4)],
            "punkte_3d": [p for p in pts if p]}


def auswerten(doc, striche=None, objekte=None, blick=None, quelle="stift", bitmap=None):
    """Striche deuten und als Vorschau zeigen. Gibt Meldungszeilen zurueck.
    striche: [{"px": [(x, y), ...], "farbe": "rot"}] in Bildpunkten des Blicks (eigener Stift)
    objekte: Kurven und Texte aus dem Dokument (Rhino-Markup); ohne beides: der offene Stapel des Stifts."""
    if striche is None and objekte is None:
        return stapel_auswerten(doc) or ["keine neuen Striche"]
    kfg = konfig(doc)
    _ebenen(doc)
    _ACHSE.clear()
    if blick is None:
        blick = Blick(_ansicht(doc).ActiveViewport, doc)
    d = laden(doc); _abgleich(doc, d); speichern(doc, d)
    zl = ziele(doc, kfg); zmap = {z["id"]: z for z in zl}
    zv = vorschau_ziele(doc)
    S, texte = [], []
    for s in striche or []:
        px = geste.abtasten(s["px"], 48)
        if len(px) >= 2:
            S.append({"px": px, "farbe": s.get("farbe", "rot")})
    for o in objekte or []:
        g = o.Geometry
        if isinstance(g, Rhino.Geometry.Curve):
            px = _px_aus_kurve(blick, o)
            if len(px) >= 2:
                f = o.Attributes.DrawColor(doc)
                S.append({"px": px, "farbe": _farbname(f.R, f.G, f.B)})
        elif isinstance(g, (Rhino.Geometry.TextDot, Rhino.Geometry.AnnotationBase)):
            texte.append(o)
    if not S and not texte:
        return ["keine neuen Striche"]
    for s in S:
        s["tr"] = _spur(blick, s["px"], zl, zv, kfg)
    H = float(blick.Size.Height)
    G = geste.gruppieren([s["px"] for s in S], 0.06 * H)
    stempel = time.strftime("%Y%m%d_%H%M%S") + "_%03d" % (int(time.time() * 1000) % 1000)
    bild, faktor = "", 1.0
    if bitmap is not None:                      # Bild aus dem Rhino-Markup (zeigt die Striche in der Ansicht)
        try:
            bild = os.path.join(ordner(doc), "skizze_%s.png" % stempel)
            bitmap.Save(bild); faktor = bitmap.Width / float(max(blick.Size.Width, 1))
        except Exception:
            bild = ""
    if not bild and not kfg.get("ohne_bild"):
        bild, faktor = _bild_blick(doc, blick, S, os.path.join(ordner(doc), "skizze_%s.png" % stempel))
    try:                                        # Mitschnitt der rohen Striche: Grundlage, um die Erkennung an echten Skizzen zu verbessern
        mo = os.path.join(ordner(doc), "mitschnitt"); os.makedirs(mo, exist_ok=True)
        with open(os.path.join(mo, "striche_%s.json" % stempel), "w", encoding="utf-8") as f:
            json.dump({"ansicht": blick.Name, "perspektive": blick.IsPerspectiveProjection, "groesse": [blick.Size.Width, blick.Size.Height],
                       "kamera": [list(map(round, (blick.CameraLocation.X, blick.CameraLocation.Y, blick.CameraLocation.Z))),
                                  list(map(round, (blick.CameraTarget.X, blick.CameraTarget.Y, blick.CameraTarget.Z)))],
                       "quelle": quelle, "bild": bild,
                       "striche": [{"farbe": s["farbe"], "px": [[round(x, 1), round(y, 1)] for x, y in s["px"]],
                                    "trifft": [t["z"]["name"] if t["z"] else None for t in s["tr"]]} for s in S],
                       "gesten": [{"form": g["form"], "idx": g["idx"]} for g in G]}, f, ensure_ascii=False)
    except Exception:
        pass

    meld = []
    roh, durch = [], []
    for g in G:
        alle_tr = []
        for i in g["idx"]:
            alle_tr += S[i]["tr"]
        vor = collections.Counter(t["v"] for t in alle_tr if t.get("v"))
        moebel_n = sum(1 for t in alle_tr if t["z"] and t["z"]["rolle"] == "moebel" and not t.get("v"))
        if g["form"] in ("kritzel", "kreuz") and vor and sum(vor.values()) >= 0.45 * len(alle_tr) \
                and sum(vor.values()) >= 1.5 * moebel_n:
            durch += [rid for rid, c in vor.items() if c >= 0.2 * len(alle_tr)]       # Vorschau durchgestrichen
            continue
        for v in _deuten(g, S, zl, zmap, blick, kfg):
            v["_px"] = g["mitte"]; v["_bbox"] = g["bbox"]; v["form"] = g["form"]; v["strich"] = _strichinfo(g, S)
            # Gelerntes: wurde diese Deutung in derselben Lage schon mehrfach umgestellt, gleich die bevorzugte nehmen
            v["lern"] = "%s|%s" % (g["form"], v["art"])
            zaehl = (kfg.get("gelernt") or {}).get(v["lern"]) or {}
            if zaehl:
                lieber = max(zaehl, key=lambda k: zaehl[k])
                if lieber != v["art"] and lieber in v.get("alternativen", []) and zaehl[lieber] >= 2 \
                        and zaehl[lieber] > zaehl.get(v["art"], 0):
                    v["alternativen"] = [x for x in v["alternativen"] if x != lieber] + [v["art"]]
                    v["art"] = lieber; v["gelernt"] = True
                    v["geo"].pop("oz", None); v["geo"].pop("th", None)
            gemerkt = _merke_anwenden(v, kfg)
            if v["art"] in ("fenster", "tuer") and not gemerkt:
                v["mass_offen"] = True           # Rueckfrage: die Masse sind nur angenommen
            if v["art"] in IFC:
                v["ifc"] = {"klasse": IFC[v["art"]][0], "typ": IFC[v["art"]][1]}
            roh.append(v)
    if durch:
        durch = sorted(set(durch))
        verwerfen(doc, durch)
        meld.append("durchgestrichen und verworfen: " + ", ".join(durch))
    d = laden(doc)
    # Schleife um Moebel + Pfeil, der darin beginnt -> gemeinsam verschieben
    for v in list(roh):
        poly = v.pop("_schleife", None)
        if not poly:
            continue
        for g in G:
            if g["form"] != "pfeil" or not geste.innen(g["start"], poly):
                continue
            pf = next((w for w in roh if w.get("_px") == g["mitte"] and w["form"] == "pfeil"), None)
            s = S[g["schaft_idx"]]
            k = min(range(len(s["px"])), key=lambda i: geste._d(s["px"][i], g["spitze"]))
            ziel = s["tr"][k]["boden"]
            if pf is None or not ziel:
                continue
            ids = [zmap[z["id"]] for z in v["ziele"] if z["id"] in zmap]
            mx = sum(z["bb"].Center.X for z in ids) / len(ids); my = sum(z["bb"].Center.Y for z in ids) / len(ids)
            raum = v.pop("_raum", False)
            v.update({"art": "verschieben", "alternativen": ["notiz"] if raum else ["moebel_weg", "notiz"], "sicher": 0.7,
                      "text": "Raum" if raum else "",
                      "geo": {"vektor": [round(ziel[0] - mx), round(ziel[1] - my)]}})
            roh.remove(pf)
            break
    # Schrift und Texte an den naechsten Vorschlag haengen, sonst eigene Notiz
    # (Schrift selbst zaehlt nie als Anker: sonst haengte sich Schrift auf einem Bauteil an sich selbst und verschwaende)
    fest = [v for v in roh if v["form"] != "schrift" and (v["art"] != "notiz" or v["ziele"])]
    for v in list(roh):
        if v["form"] != "schrift":
            continue
        ausschnitt = _ausschnitt(bild, faktor, v["_bbox"], os.path.join(ordner(doc), "notiz_%s_%d.png" % (stempel, roh.index(v))))
        nah = min(fest, key=lambda w: geste._d(w["_px"], v["_px"])) if fest else None
        if nah is not None and geste._d(nah["_px"], v["_px"]) < 0.2 * H:
            nah["schrift_bild"] = ausschnitt; nah["ki"] = True
            roh.remove(v)
        else:
            v["schrift_bild"] = ausschnitt
    for o in texte:
        g = o.Geometry
        text = (g.Text if isinstance(g, Rhino.Geometry.TextDot) else g.PlainText) or ""
        if not text.strip():
            continue
        ort = g.Point if isinstance(g, Rhino.Geometry.TextDot) else g.GetBoundingBox(True).Center
        s = blick.WorldToClient(ort); px = (s.X, s.Y)
        nah = min(fest, key=lambda w: geste._d(w["_px"], px)) if fest else None
        if nah is not None and geste._d(nah["_px"], px) < 0.3 * H:
            nah["text"] = (nah.get("text", "") + " " + text).strip(); nah["ki"] = True
        else:
            roh.append({"art": "notiz", "alternativen": [], "geo": {}, "ziele": [], "sicher": 0.0, "text": text, "form": "text",
                        "_px": px, "_bbox": [px[0] - 40, px[1] - 40, px[0] + 40, px[1] + 40]})

    neu = []
    kamera = _kamera(blick)
    for v in roh:
        d["zaehler"] += 1
        v["id"] = "%s%d" % (kfg.get("praefix", "R"), d["zaehler"])
        v["status"] = "offen"; v["quelle"] = quelle; v["ansicht"] = blick.Name; v["bild"] = bild
        v["kamera"] = kamera
        v["zeit"] = time.strftime("%Y-%m-%d %H:%M"); v.setdefault("text", "")
        if v["art"] == "gh":
            v["ki"] = True
        if v["art"] == "notiz":
            v["ki"] = True
            ort = _ort_aus_bild(blick, v["_px"], zl, kfg)
            v["geo"] = {"ort": [round(ort.X), round(ort.Y), round(ort.Z)]} if ort else {}
        v["rahmen_px"] = [round(x * faktor) for x in v["_bbox"]]
        v.pop("_px", None); v.pop("_bbox", None)
        d["liste"].append(v)
        _vorschau(doc, v, kfg)
        neu.append(v["id"])
        meld.append("%s %s%s" % (v["id"], _titel(v), "  -> KI" if v.get("ki") else ""))
    speichern(doc, d)
    if neu:
        _merken("stapel", neu)
    doc.Views.Redraw()
    ki = sum(1 for v in roh if v.get("ki"))
    if neu:
        status("%d %s%s" % (len(neu), "neuer Vorschlag" if len(neu) == 1 else "neue Vorschläge", " · %d für die KI" % ki if ki else ""))
    elif durch:
        status("Verworfen: " + ", ".join(durch))
    else:
        status("Nichts erkannt")
    return meld or ["nichts erkannt"]


def _ort_aus_bild(blick, px, zl, kfg):
    a, r = _strahl_px(blick, px[0], px[1])
    h = _schuss(a, r, zl, blick.clips)
    if h:
        return h[1]
    b = _boden(a, r, kfg["boden_z"])
    return Point3d(b[0], b[1], kfg["boden_z"]) if b else None


def _bild_blick(doc, blick, S, pfad):
    """Bild der Ansicht, wie sie beim Zeichnen war, mit den Strichen darauf (fuer die KI und das Protokoll)."""
    view = None
    for v in doc.Views.GetStandardRhinoViews():
        if str(v.ActiveViewport.Id) == str(blick.Id):
            view = v
    if view is None:
        return "", 1.0
    vp = view.ActiveViewport
    anders_ = not blick.gleich(vp)
    alt = Rhino.DocObjects.ViewportInfo(vp) if anders_ else None
    try:
        if anders_:
            vp.SetViewProjection(blick.info, True); view.Redraw()
        w, h = blick.Size.Width, blick.Size.Height
        f = min(1.0, 1600.0 / max(w, 1))
        bmp = view.CaptureToBitmap(System.Drawing.Size(int(w * f), int(h * f)))
        if bmp is None:
            return "", 1.0
        g = System.Drawing.Graphics.FromImage(bmp)
        try:
            g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias
            for s in S:
                c = STIFTE.get(s["farbe"], STIFTE["rot"])
                stift_ = System.Drawing.Pen(System.Drawing.Color.FromArgb(c[0], c[1], c[2]), max(2.0, 4.0 * f))
                pts = System.Array[System.Drawing.PointF]([System.Drawing.PointF(x * f, y * f) for x, y in s["px"]])
                if len(s["px"]) >= 2:
                    g.DrawLines(stift_, pts)
        finally:
            g.Dispose()
        bmp.Save(pfad)
        return pfad, f
    except Exception:
        return "", 1.0
    finally:
        if anders_ and alt is not None:
            vp.SetViewProjection(alt, True); view.Redraw()


def _ausschnitt(bild, faktor, bb, pfad, rand=60):
    try:
        bmp = System.Drawing.Bitmap(bild)
        x0 = max(0, int(bb[0] * faktor) - rand); y0 = max(0, int(bb[1] * faktor) - rand)
        x1 = min(bmp.Width, int(bb[2] * faktor) + rand); y1 = min(bmp.Height, int(bb[3] * faktor) + rand)
        teil = bmp.Clone(System.Drawing.Rectangle(x0, y0, max(1, x1 - x0), max(1, y1 - y0)), bmp.PixelFormat)
        teil.Save(pfad); bmp.Dispose()
        return pfad
    except Exception:
        return ""


# ------------------------------------------------------------------------------------------------ Vorschau
# Die Vorschau ist reine Ueberlagerung: halbtransparente Flaechen, feine bzw. gestrichelte Kanten, dunkle Beschriftung.
# Nichts davon liegt als Objekt im Dokument - das Modell bleibt sauber, bis gebaut wird.
STIL = {   # Gruppe: (Farbe, Durchsicht der Flaeche 0..1, Kanten gestrichelt, Kantenstaerke)
    "Neu": ((255, 69, 58), 0.74, False, 2),
    "Abbruch": ((255, 204, 0), 0.62, True, 2),
    "Öffnung": ((10, 132, 255), 0.66, False, 2),
    "Weg": ((48, 209, 88), 0.84, True, 2),
    "Notiz": ((191, 90, 242), 0.9, True, 1),
    "Kurve": ((28, 28, 30), 1.0, False, 2),
}


def _mass(v):
    g = v["geo"]
    if "p0" in g:
        a, b = (g["w0"], g["w1"]) if v["art"] == "abbruch_ganz" else (g["p0"], g["p1"])
        return (" %.2f m" % (math.hypot(b[0] - a[0], b[1] - a[1]) / 1000.0)).replace(".", ",")
    if v["art"] in ("wand_neu", "raum") and g.get("punkte"):
        p = g["punkte"] + ([g["punkte"][0]] if v["art"] == "raum" else [])
        L = sum(math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) for i in range(len(p) - 1))
        return (" %.2f m" % (L / 1000.0)).replace(".", ",")
    if v["art"] in ("moebel_weg", "verschieben"):
        return " (%d)" % len(v["ziele"])
    return ""


def _m(mm):
    return ("%.2f" % (mm / 1000.0)).replace(".", ",")


def _titel(v):
    t = NAME.get(v["art"], v["art"]) + _mass(v)
    g = v["geo"]
    try:                                         # die angenommenen Masse gehoeren ins Schild: man sieht sofort, was gebaut wuerde
        kfg = STANDARD
        if v["art"] in ("fenster", "tuer"):      # mit den Massen des Projekts, nicht den Vorgaben: sonst zeigt das Schild anderes als gebaut wird
            try:
                kfg = konfig(Rhino.RhinoDoc.ActiveDoc)
            except Exception:
                pass
        if v["art"] == "fenster":
            z0, z1 = _oz(v, kfg)
            t = "Fenster %s × %s m · Brüstung %s" % (_m(math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1])), _m(z1 - z0), _m(z0 - g["z0"]))
        elif v["art"] == "tuer":
            z0, z1 = _oz(v, kfg)
            t = "Tür %s × %s m" % (_m(math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1])), _m(z1 - z0))
        elif v["art"] in ("wand_neu", "raum"):
            t += " · d %s cm" % ("%.1f" % (g["dicke"] / 10.0)).replace(".", ",").replace(",0", "")
        elif v["art"] in ("aufstocken", "kappen"):
            t = "%s: %s → %s m" % (NAME[v["art"]], _m(g["z1"] - g["z0"]), _m(g["z1_neu"] - g["z0"]))
        elif v["art"] == "kurve":
            n = len(g.get("teile", []))
            t = "Kurve" if n == 1 else "%d Kurven" % n
    except Exception:
        pass
    if v.get("text"):
        t += ": " + v["text"]
    return t


def _oz(v, kfg):
    g = v["geo"]
    if v["art"] == "tuer":
        return g["z0"] + kfg["tuer"][1], g["z0"] + kfg["tuer"][1] + g.get("th", kfg["tuer"][2] - kfg["tuer"][1])
    if g.get("oz"):
        return g["oz"][0], g["oz"][1]
    return g["z0"] + kfg["fenster"][0], g["z0"] + kfg["fenster"][1]


def _koerper(doc, v, kfg):
    """Vorschaugeometrie eines Vorschlags: Liste von Geometrien."""
    art = v["art"]; g = v["geo"]; out = []
    bz = kfg["boden_z"]
    if art in ("abbruch", "abbruch_ganz"):
        a, b = (g["w0"], g["w1"]) if art == "abbruch_ganz" else (g["p0"], g["p1"])
        out.append(kasten(a, b, g["dicke"] + 40, g["z0"], g["z1"] + 20, 10))
    elif art in ("tuer", "fenster"):
        z0, z1 = _oz(v, kfg)
        out.append(kasten(g["p0"], g["p1"], g["dicke"] + 50, z0, z1))
    elif art == "aufstocken":
        out.append(kasten(g["w0"], g["w1"], g["dicke"], g["z1"], g["z1_neu"]))
    elif art == "kappen":
        out.append(kasten(g["w0"], g["w1"], g["dicke"] + 40, g["z1_neu"], g["z1"] + 20, 10))
    elif art == "kurve":
        out += kurven(v)
    elif art in ("wand_neu", "raum"):
        pts = g["punkte"] + ([g["punkte"][0]] if art == "raum" else [])
        for i in range(len(pts) - 1):
            out.append(kasten(pts[i], pts[i + 1], g["dicke"], bz, bz + g["hoehe"], g["dicke"] / 2.0 if len(pts) > 2 else 0))
    elif art in ("zone", "weg"):
        pts = [Point3d(p[0], p[1], bz + 30) for p in g["punkte"]]
        if art == "zone":
            pts.append(pts[0])
        out.append(Rhino.Geometry.PolylineCurve(pts))
    elif art == "gh" and g.get("rahmen"):
        r = g["rahmen"]
        kiste = Box(BoundingBox(Point3d(*r[0]), Point3d(*r[1]))).ToBrep()
        if kiste is not None:
            out += list(kiste.DuplicateEdgeCurves())
    elif art in ("moebel_weg", "verschieben"):
        vek = g.get("vektor", [0, 0])
        for z in v["ziele"]:
            try:
                o = doc.Objects.FindId(System.Guid(z["id"]))
            except Exception:
                o = None
            if o is None:
                continue
            bb = o.Geometry.GetBoundingBox(True)
            bb.Inflate(30)
            if art == "verschieben":
                m = bb.Center
                out.append(Rhino.Geometry.LineCurve(Point3d(m.X, m.Y, bb.Max.Z), Point3d(m.X + vek[0], m.Y + vek[1], bb.Max.Z)))
                bb = BoundingBox(bb.Min + Vector3d(vek[0], vek[1], 0), bb.Max + Vector3d(vek[0], vek[1], 0))
            out.append(Box(bb).ToBrep())
    return [x for x in out if x is not None]


def _vs(doc):
    """Vorschau-Speicher dieses Dokuments und Datenordners: {Kennung: Zeichendaten}. Wird beim ersten Zugriff aus der Datei gefuellt."""
    alle = _zustand().setdefault("vorschau", {})
    key = ordner(doc)
    e = alle.get(key)
    if e is None or e["doc"] != doc.RuntimeSerialNumber:
        e = {"doc": doc.RuntimeSerialNumber, "dinge": {}}
        alle[key] = e
        try:
            kfg = konfig(doc)
            for v in laden(doc)["liste"]:
                if v["status"] == "offen":
                    _vorschau(doc, v, kfg)
        except Exception:
            pass
    return e["dinge"]


def _vorschau(doc, v, kfg):
    """Zeichendaten eines Vorschlags (neu) anlegen."""
    dinge = _vs(doc)
    gruppe = GRUPPE.get(v["art"], "Notiz")
    geos = _koerper(doc, v, kfg)
    bb = BoundingBox.Empty
    flaechen, kanten, kurven = [], [], []
    for geo in geos:
        bb.Union(geo.GetBoundingBox(True))
        if isinstance(geo, Brep):
            flaechen.append(geo)
            for ed_ in geo.Edges:
                kanten.append((ed_.PointAtStart, ed_.PointAtEnd))
        elif isinstance(geo, Rhino.Geometry.Curve):
            ok, pl = geo.TryGetPolyline()
            pts = list(pl) if ok else [geo.PointAt(t) for t in (geo.DivideByCount(24, True) or [])]
            for i in range(len(pts) - 1):
                kanten.append((pts[i], pts[i + 1]))
            if geo.IsClosed and v["art"] == "zone":
                try:
                    flaechen += list(Brep.CreatePlanarBreps(geo, doc.ModelAbsoluteTolerance) or [])
                except Exception:
                    pass
    if bb.IsValid:
        ort = Point3d(bb.Center.X, bb.Center.Y, bb.Max.Z)
    elif v["geo"].get("ort"):
        ort = Point3d(*v["geo"]["ort"])
    else:
        ort = None
        for z in v.get("ziele", []):
            try:
                o = doc.Objects.FindId(System.Guid(z["id"]))
            except Exception:
                o = None
            if o is not None:
                b2 = o.Geometry.GetBoundingBox(True)
                ort = Point3d(b2.Center.X, b2.Center.Y, b2.Max.Z)
                break
    if ort is not None:
        ort = _unter_schnitt(doc, ort)
    titel = _titel(v)
    if v["art"] == "notiz":
        titel = v.get("text") or "Notiz"
    if v.get("gelernt"):
        titel += "  ·  gelernt"
    if v.get("mass_offen") and not v.get("frage"):
        titel += "  ·  Maße?"
    dinge[v["id"]] = {"id": v["id"], "art": v["art"], "gruppe": gruppe, "titel": titel, "frage": v.get("frage", ""),
                      "ki": bool(v.get("ki")), "ort": ort, "flaechen": flaechen, "kanten": kanten, "bb": bb,
                      "sicher": v.get("sicher", 0.5)}


def _unter_schnitt(doc, p):
    """Beschriftung auf die sichtbare Seite aller Schnittebenen ruecken."""
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = False
    s.ObjectTypeFilter = Rhino.DocObjects.ObjectType.ClipPlane
    for o in doc.Objects.GetObjectList(s):
        try:
            c = o.Geometry.Plane
            if len(list(o.Geometry.ViewportIds())) == 0:
                continue
            ab = (p - c.Origin) * c.Normal
            if ab < 40.0:
                p = p + c.Normal * (40.0 - ab)
        except Exception:
            pass
    return p


def _vorschau_weg(doc, rid):
    _vs(doc).pop(rid, None)


def _objekt(doc, oid):
    try:
        return doc.Objects.FindId(System.Guid(oid))
    except Exception:
        return None


def _lebt(o):
    """Objekt da und nicht von einem gebauten Vorschlag ersetzt (ersetzte Originale liegen ausgeblendet beiseite)."""
    return o is not None and not o.IsDeleted and not o.Attributes.GetUserString("rs.ersetzt_durch")


def _nachfolger(doc, o):
    """Was an die Stelle eines ersetzten Bauteils getreten ist: die Stuecke desselben Vorschlags am selben Ort,
    ohne das Abgebrochene (gibt es nur Abbruch, dann der)."""
    rid = o.Attributes.GetUserString("rs.ersetzt_durch")
    bb = o.Geometry.GetBoundingBox(True)
    bb.Inflate(20.0)
    kand = []
    for x in doc.Objects:
        if x.Id == o.Id or x.Attributes.GetUserString("rs.bau") != rid:
            continue
        xb = x.Geometry.GetBoundingBox(True)
        if xb.IsValid and BoundingBox.Intersection(bb, xb).IsValid:
            kand.append(x)
    bleibt = [x for x in kand if not doc.Layers[x.Attributes.LayerIndex].FullPath.startswith("Rotstift::Abbruch")]
    return bleibt or kand


def _abgleich(doc, d):
    """Offene Vorschlaege (Notizen, Fragen) haengen an Bauteilen. Baut ein anderer Vorschlag ein Bauteil um (Wand geteilt,
    gekappt, Oeffnung geschnitten), folgen sie dem neuen Stueck; wird das zurueckgenommen, kehren sie zum Original zurueck.
    Jedes Ziel merkt sich seinen Weg in "kette" (fruehere IDs). Ein Ziel, das ganz fehlt, bleibt stehen (nichts verschwindet still).
    Rueckgabe: die Vorschlaege, deren Ziele sich geaendert haben (ihre Vorschau muss neu gezeichnet werden)."""
    neu_gezielt = []
    for v in d.get("liste", []):
        if v.get("status") != "offen" or not v.get("ziele"):
            continue
        neu = []
        geaendert = False
        for z in v["ziele"]:
            o = _objekt(doc, z.get("id", ""))
            if _lebt(o):
                neu.append(z); continue
            kette = list(z.get("kette") or [])
            zurueck = None
            for i in range(len(kette) - 1, -1, -1):          # Bauen zurueckgenommen: frueheres Bauteil lebt wieder
                if _lebt(_objekt(doc, kette[i])):
                    zurueck = i; break
            if zurueck is not None:
                z2 = dict(z); z2["id"] = kette[zurueck]; z2["kette"] = kette[:zurueck]
                if not z2["kette"]:
                    z2.pop("kette"); z2.pop("gefolgt", None)
                if all(x.get("id") != z2["id"] for x in neu):
                    neu.append(z2)
                geaendert = True; continue
            if o is not None and o.Attributes.GetUserString("rs.ersetzt_durch"):
                nf = _nachfolger(doc, o)
                if nf:
                    for x in nf:
                        if all(y.get("id") != str(x.Id) for y in neu):
                            z2 = dict(z); z2["id"] = str(x.Id); z2["kette"] = kette + [z["id"]]
                            z2["gefolgt"] = o.Attributes.GetUserString("rs.ersetzt_durch")
                            neu.append(z2)
                    geaendert = True; continue
            neu.append(z)
        if geaendert:
            v["ziele"] = neu
            neu_gezielt.append(v)
    if neu_gezielt:
        kfg = konfig(doc)
        for v in neu_gezielt:
            try:
                _vorschau(doc, v, kfg)               # Schild und Markierung an das neue Bauteil
            except Exception:
                pass
    return neu_gezielt


def _gewaehlt(doc):
    """Markierte Vorschlaege, soweit sie noch offen sind (eine Markierung auf Erledigtem darf nichts blockieren)."""
    gew = list(_zustand().get("gewaehlt") or [])
    if not gew:
        return []
    offen = set(v["id"] for v in laden(doc)["liste"] if v["status"] == "offen")
    gew = [g for g in gew if g in offen]
    _zustand()["gewaehlt"] = gew
    return gew


def _offene(d):
    return [v for v in d["liste"] if v["status"] == "offen"]


def _farbe(c, alpha=255):
    return System.Drawing.Color.FromArgb(alpha, c[0], c[1], c[2])


def _zeichne_flaechen(sender, e):
    """Halbtransparente Flaechen, mit Tiefe (verschwinden hinter Bauteilen, liegen aber sichtbar im Raum)."""
    try:
        doc = e.RhinoDoc
        alle = _zustand().get("vorschau") or {}
        gew = _zustand().get("gewaehlt") or []
        for eintrag in alle.values():
            if eintrag["doc"] != doc.RuntimeSerialNumber:
                continue
            for d in eintrag["dinge"].values():
                farbe, durch, _strich, _dicke = STIL[d["gruppe"]]
                if d["id"] in gew:
                    durch = max(0.35, durch - 0.25)
                mat = Rhino.Display.DisplayMaterial(_farbe(farbe), durch)
                for b in d["flaechen"]:
                    e.Display.DrawBrepShaded(b, mat)
    except Exception:
        pass


_BREITEN = {}


def _textbreite(e, text):
    """Breite eines Schildtextes in Bildpunkten (gemessen, sonst geschaetzt)."""
    if text in _BREITEN:
        return _BREITEN[text]
    b = 7.2 * len(text)
    try:
        r = e.Display.Measure2dText(text, Point2d(0, 0), False, 0.0, 13, "Segoe UI")
        if r.Width > 0:
            b = float(r.Width)
    except Exception:
        pass
    if len(_BREITEN) > 400:
        _BREITEN.clear()
    _BREITEN[text] = b
    return b


def _strichel(e, a, b, col, dicke, an=9.0, aus=6.0):
    """Gestrichelte Linie zwischen zwei Raumpunkten, Strichlaenge in Bildpunkten (bleibt beim Zoomen gleich)."""
    vp = e.Viewport
    if vp.IsPerspectiveProjection:
        r = vp.CameraDirection
        if (a - vp.CameraLocation) * r <= 0 or (b - vp.CameraLocation) * r <= 0:
            return                               # hinter der Kamera
    p = vp.WorldToClient(a); q = vp.WorldToClient(b)
    dx, dy = q.X - p.X, q.Y - p.Y
    L = math.hypot(dx, dy)
    if L < 1.0 or L > 20000:
        return
    ux, uy = dx / L, dy / L
    t = 0.0
    while t < L:
        t1 = min(L, t + an)
        e.Display.Draw2dLine(System.Drawing.PointF(p.X + ux * t, p.Y + uy * t), System.Drawing.PointF(p.X + ux * t1, p.Y + uy * t1), col, dicke)
        t = t1 + aus


def _kurz(t, n):
    t = (t or "").strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def schild_text(d):
    """Was auf dem Schild steht: (Haupttext, grauer Nebentext). Kurz – Einzelheiten stehen im Fenster und im Menue."""
    titel = d["titel"]
    neben = ""
    if titel.startswith("Notiz für KI: "):
        titel = titel[len("Notiz für KI: "):]
    if " – " in titel:                               # Hinweis hinter dem Gedankenstrich wandert in den Nebentext
        titel, neben = titel.split(" – ", 1)
    k = titel.find(" (")
    if k > 0 and len(titel) > 30:                    # Aufzaehlung in Klammern nur, wenn Platz ist
        titel = titel[:k]
    frage = d.get("frage") or ""
    if frage.startswith("wartet auf KI"):
        neben = "KI arbeitet …" if ((_zustand().get("ki") or {}).get("lauf") or {}).get("fertig") is False else "wartet auf KI"
    elif frage:
        neben = frage
    elif d.get("ki") and not neben:
        neben = "von der KI"
    return _kurz(titel, 34), _kurz(neben, 30)


def _zeichne_vorschau(e):
    """Kanten und Beschriftung im Vordergrund."""
    doc = e.RhinoDoc
    alle = _zustand().get("vorschau") or {}
    gew = _zustand().get("gewaehlt") or []
    schilder = []
    for eintrag in alle.values():
        if eintrag["doc"] != doc.RuntimeSerialNumber:
            continue
        for d in eintrag["dinge"].values():
            farbe, _durch, gestrichelt, dicke = STIL[d["gruppe"]]
            markiert = d["id"] in gew
            col = _farbe(farbe, 255 if markiert else 215)
            for a, b in d["kanten"]:
                if gestrichelt:
                    _strichel(e, a, b, col, float(dicke + (1 if markiert else 0)))
                else:
                    e.Display.DrawLine(a, b, col, dicke + (1 if markiert else 0))
            if d["ort"] is not None:
                s = e.Viewport.WorldToClient(d["ort"])
                if (d["ort"] - e.Viewport.CameraLocation) * e.Viewport.CameraDirection > 0 or not e.Viewport.IsPerspectiveProjection:
                    schilder.append([s.X, s.Y, d, markiert])
    # Schilder: dunkle Kapsel. Links die Kennung auf der Farbe der Gruppe, dann was gebaut wuerde, grau der Zustand,
    # rechts ein Winkel (= anklickbar). Uebereinanderliegende ruecken nach oben.
    H = 26.0
    schilder.sort(key=lambda t: t[1])
    belegt = []
    treffer = []
    for x, y, d, markiert in schilder:
        text, neben = schild_text(d)
        tb = _textbreite(e, text); nb = _textbreite(e, neben) if neben else 0.0
        mb = max(26.0, _textbreite(e, d["id"]) + 12.0)                 # Marke mit der Kennung
        breite = 4.0 + mb + 9.0 + tb + ((10.0 + nb) if neben else 0.0) + 9.0 + 7.0 + 11.0
        cx, cy = x, y - 32.0
        versuche = 0
        while any(abs(cx - bx) < (breite + bw) / 2.0 + 6 and abs(cy - by) < H + 4 for bx, by, bw in belegt) and versuche < 12:
            cy -= H + 5; versuche += 1
        belegt.append((cx, cy, breite))
        treffer.append((cx, cy, breite, H, d["id"]))
        farbe = STIL[d["gruppe"]][0]
        hell = (0.299 * farbe[0] + 0.587 * farbe[1] + 0.114 * farbe[2]) > 150
        e.Display.Draw2dLine(System.Drawing.PointF(x, y), System.Drawing.PointF(cx, cy + H / 2.0), _farbe((255, 255, 255), 120), 1.0)
        e.Display.DrawRoundedRectangle(System.Drawing.PointF(x, y), 7.0, 7.0, 3.5, _farbe((255, 255, 255), 235), 1.0, _farbe(farbe))
        rand = _farbe((255, 255, 255), 235) if markiert else _farbe((255, 255, 255), 40)
        e.Display.DrawRoundedRectangle(System.Drawing.PointF(cx, cy), breite, H, H / 2.0, rand, 2.0 if markiert else 1.0, _farbe((22, 22, 25), 232))
        links = cx - breite / 2.0
        e.Display.DrawRoundedRectangle(System.Drawing.PointF(links + 4.0 + mb / 2.0, cy), mb, H - 8.0, (H - 8.0) / 2.0, _farbe(farbe), 0.0, _farbe(farbe))
        ib = _textbreite(e, d["id"])
        e.Display.Draw2dText(d["id"], _farbe((20, 20, 22) if hell else (255, 255, 255)), Point2d(links + 4.0 + (mb - ib) / 2.0, cy - 7.0), False, 13, "Segoe UI")
        tx = links + 4.0 + mb + 9.0
        e.Display.Draw2dText(text, _farbe((245, 245, 247)), Point2d(tx, cy - 8.0), False, 13, "Segoe UI")
        if neben:
            e.Display.Draw2dText(neben, _farbe((160, 160, 166)), Point2d(tx + tb + 10.0, cy - 8.0), False, 13, "Segoe UI")
        wx = links + breite - 11.0 - 3.5                              # Winkel nach unten
        grau = _farbe((160, 160, 166))
        e.Display.Draw2dLine(System.Drawing.PointF(wx - 3.5, cy - 1.5), System.Drawing.PointF(wx, cy + 2.0), grau, 1.5)
        e.Display.Draw2dLine(System.Drawing.PointF(wx, cy + 2.0), System.Drawing.PointF(wx + 3.5, cy - 1.5), grau, 1.5)
    if e.Viewport.Size.Width == e.Viewport.ParentView.ActiveViewport.Size.Width:      # nicht bei Bildaufnahmen in anderer Groesse
        _zustand().setdefault("schilder", {})[str(e.Viewport.Id)] = treffer


# --- Schilder anklicken: Menue direkt am Vorschlag
def schild_bei(vid, x, y):
    """Kennung des Vorschlags, dessen Schild an diesem Bildpunkt der Ansicht liegt (oder None)."""
    for cx, cy, b, h, rid in reversed((_zustand().get("schilder") or {}).get(str(vid), [])):
        if abs(x - cx) <= b / 2.0 + 4 and abs(y - cy) <= h / 2.0 + 4:
            return rid
    return None


def schild_punkte(doc, rid):
    """Was das Menue am Schild anbietet: Liste (Text, Aktion, Argument); Text '-' = Trennstrich."""
    v = next((x for x in laden(doc)["liste"] if x["id"] == rid and x["status"] == "offen"), None)
    if v is None:
        return []
    out = []
    if v["art"] not in ("notiz", "gh"):
        out.append(("Bauen", "bauen", [rid]))
    for alt in v.get("alternativen", []):
        if alt != "notiz":
            out.append(("Stattdessen: " + NAME.get(alt, alt), "anders_art", (rid, alt)))
    try:
        p = parameter(doc, rid)
    except Exception:
        p = None
    if p and p.get("vorgaben"):
        out.append(("-", None, None))
        for vg in p["vorgaben"]:
            out.append(("Maße: " + vg["name"], "mass", (rid, dict(vg["werte"]), None)))
    if "notiz" in v.get("alternativen", []):
        out.append(("Frage an die KI daraus machen", "anders_art", (rid, "notiz")))
    out.append(("-", None, None))
    out.append(("Verwerfen", "verwerfen", [rid]))
    return out


def schild_menue(doc, rid):
    """Menue am angeklickten Schild zeigen. Die Wahl wird eingereiht (Stift oder Fenster fuehren sie aus)."""
    import Eto.Forms as ef
    punkte = schild_punkte(doc, rid)
    if not punkte:
        return
    waehlen(doc, [rid])
    m = ef.ContextMenu()
    for text, name, arg in punkte:
        if text == "-":
            m.Items.Add(ef.SeparatorMenuItem())
            continue
        it = ef.ButtonMenuItem()
        it.Text = text

        def klick(sender, e, name=name, arg=arg):
            aktion_einreihen(name, arg)
        it.Click += klick
        m.Items.Add(it)
    try:
        m.Show()
    except Exception:
        m.Show(Rhino.UI.RhinoEtoApp.MainWindow)


def maus_an():
    """Schilder auch ohne Stift anklickbar machen (Rhinos Mausereignis; ein Klick auf ein Schild waehlt nichts im Modell)."""
    import scriptcontext as sc
    alt = sc.sticky.get("rotstift_maus")
    if alt is not None:
        try:
            alt.Enabled = False
        except Exception:
            pass

    class Maus(Rhino.UI.MouseCallback):
        __namespace__ = "Rotstift%d" % int(time.time() * 1000)

        def OnMouseDown(self, e):
            try:
                st = _zustand()
                if st.get("stift") or e.MouseButton != Rhino.UI.MouseButton.Left or e.View is None:
                    return
                p = e.ViewportPoint
                rid = schild_bei(e.View.ActiveViewport.Id, p.X, p.Y)
                if rid:
                    st["schild_klick"] = rid
                    e.Cancel = True
            except Exception:
                pass
    m = Maus()
    m.Enabled = True
    sc.sticky["rotstift_maus"] = m
    return m


# ------------------------------------------------------------------------------------------------ Annehmen / Verwerfen
def _adapter(kfg):
    import importlib
    return importlib.import_module("adapter_" + kfg["adapter"])


def annehmen(doc, ids=None):
    """Vorschlaege bauen. ids = None: gewaehlte Vorschau, sonst alle offenen."""
    kfg = konfig(doc); d = laden(doc); _abgleich(doc, d)
    ids = ids or _gewaehlt(doc) or [v["id"] for v in _offene(d)]
    ad = _adapter(kfg)
    meld, gebaut = [], 0
    fertig = []
    status("Baue … (%s)" % ("Variante wird neu gebaut, ca. 20 s" if kfg["adapter"] == "leo16" else "direkt im Modell"))
    try:
        Rhino.RhinoApp.Wait()
    except Exception:
        pass
    nr = doc.BeginUndoRecord("Rotstift bauen")
    try:
        for v in d["liste"]:
            if v["id"] not in ids or v["status"] != "offen":
                continue
            if v["art"] in ("notiz", "gh"):
                meld.append("%s wartet auf die KI (%s)" % (v["id"], "Grasshopper" if v["art"] == "gh" else "Notiz")); continue
            try:
                m = ad.bauen(doc, v, kfg, sys.modules[__name__])
                v["status"] = "gebaut"; gebaut += 1; fertig.append(v["id"])
                try:
                    if v.get("lern") and v["lern"].split("|")[-1] == v["art"]:
                        _lernen(doc, v["lern"], v["art"])    # unveraendert gebaut = die Regeldeutung war richtig
                except Exception:
                    pass                                     # ein Fehler beim Merken darf "gebaut" nicht zu "nicht gebaut" machen
                _vorschau_weg(doc, v["id"])
                meld.append("%s gebaut: %s" % (v["id"], m or _titel(v)))
            except Exception as ex:
                meld.append("%s nicht gebaut: %s" % (v["id"], ex))
        if gebaut and hasattr(ad, "abschluss"):
            try:
                meld += list(ad.abschluss(doc, kfg, sys.modules[__name__]) or [])
            except Exception as ex:                  # Daten sind eingetragen, nur der Neubau scheiterte: Status trotzdem sichern,
                meld.append("Neubau fehlgeschlagen: %s – die Änderungen sind eingetragen, bitte neu bauen lassen" % ex)   # sonst wuerde doppelt gebaut
    finally:
        doc.EndUndoRecord(nr)
    speichern(doc, d)
    if fertig:
        _merken("gebaut", fertig)
    nicht = [z for z in meld if "nicht gebaut" in z]
    status(("Gebaut: " + ", ".join(fertig) if fertig else "Nichts gebaut") + (" · %d nicht" % len(nicht) if nicht else ""))
    doc.Views.Redraw()
    return meld or ["nichts offen"]


def zurueck(doc, ids=None, _verlauf=True):
    """Gebaute Vorschlaege zuruecknehmen (Befehl RsZurueck). ids = None: der zuletzt gebaute."""
    status("Nehme Gebautes zurück …")
    kfg = konfig(doc); d = laden(doc)
    gebaut = [v for v in d["liste"] if v["status"] == "gebaut"]
    ids = ids or ([gebaut[-1]["id"]] if gebaut else [])
    if not ids:
        return ["nichts Gebautes zum Zurücknehmen"]
    ad = _adapter(kfg)
    if not hasattr(ad, "zurueck"):
        return ["Beim Adapter '%s' bitte Rhinos Rückgängig (Strg+Z) benutzen." % kfg["adapter"]]
    meld = []; summe = 0
    wieder = getattr(ad, "WIEDER_OFFEN", False)      # der Vorschlag ist danach wieder offen (Vorschau zurueck) statt erledigt
    for rid in reversed(ids):                        # zuletzt Gebautes zuerst: spaetere Schnitte bauen auf frueheren auf
        try:
            n = ad.zurueck(doc, kfg, sys.modules[__name__], rid)
        except Exception as ex:
            meld.append("%s nicht zurückgenommen: %s" % (rid, ex))
            continue
        summe += n
        for v in d["liste"]:
            if v["id"] == rid and n:
                v.pop("verschoben", None)
                if wieder:
                    v["status"] = "offen"; _vorschau(doc, v, kfg)
                else:
                    v["status"] = "zurueckgenommen"
        meld.append("%s zurückgenommen%s" % (rid, " – wieder als Vorschlag offen" if wieder else "") if n else "%s: nichts gefunden" % rid)
    if summe and hasattr(ad, "abschluss"):
        meld += list(ad.abschluss(doc, kfg, sys.modules[__name__]) or [])[:1]
    status("Zurückgenommen: " + ", ".join(ids) if summe else "Nichts zurückgenommen")
    speichern(doc, d); doc.Views.Redraw()
    return meld


def verwerfen(doc, ids=None, _verlauf=True):
    """ids = None: gewaehlte Vorschau, sonst der letzte offene Vorschlag."""
    d = laden(doc); _abgleich(doc, d)
    offen = _offene(d)
    ids = ids or _gewaehlt(doc) or ([offen[-1]["id"]] if offen else [])
    weg = []
    for v in d["liste"]:
        if v["id"] in ids and v["status"] == "offen":
            v["status"] = "verworfen"; _vorschau_weg(doc, v["id"]); weg.append(v["id"])
    speichern(doc, d); doc.Views.Redraw()
    if weg and _verlauf:
        _merken("verworfen", weg)
    status("Verworfen: " + ", ".join(weg) if weg else "Nichts zu verwerfen")
    return ["verworfen: " + (", ".join(weg) or "-")]


def anders(doc, ids=None, art=None, lernen=True):
    """Naechste Deutung (oder die genannte Art) fuer gewaehlte bzw. den letzten Vorschlag.
    lernen=False: die Umstellung kommt von der KI und zaehlt nicht als Korrektur des Menschen."""
    kfg = konfig(doc); d = laden(doc); _abgleich(doc, d)
    offen = _offene(d)
    ids = ids or _gewaehlt(doc) or ([offen[-1]["id"]] if offen else [])
    meld = []
    for v in d["liste"]:
        if v["id"] not in ids or v["status"] != "offen" or not v.get("alternativen"):
            continue
        neu = art if art in v["alternativen"] else v["alternativen"][0]
        _merken("anders", v["id"], v["art"], list(v["alternativen"]))
        v["alternativen"] = [x for x in v["alternativen"] if x != neu] + [v["art"]]
        v["art"] = neu
        if lernen:
            _lernen(doc, v.get("lern"), neu)         # die Korrektur merken: beim naechsten Mal gleich so vorschlagen
        v["geo"].pop("oz", None); v["geo"].pop("th", None)
        v.pop("mass_offen", None)
        if neu in ("fenster", "tuer") and not _merke_anwenden(v, kfg):
            v["mass_offen"] = True
        if neu in IFC:
            v["ifc"] = {"klasse": IFC[neu][0], "typ": IFC[neu][1]}
        if neu == "notiz":
            v["ki"] = True
        _vorschau(doc, v, kfg)
        meld.append("%s jetzt: %s" % (v["id"], _titel(v)))
    speichern(doc, d); doc.Views.Redraw()
    status(meld[-1] if meld else "Keine andere Deutung")
    return meld or ["keine andere Deutung"]


# ------------------------------------------------------------------------------------------------ Masse, Merken, IFC
IFC = {   # Art: (IfcClass, PredefinedType) nach IFC 4
    "wand_neu": ("IfcWall", "STANDARD"), "raum": ("IfcWall", "STANDARD"), "abbruch": ("IfcWall", ""), "abbruch_ganz": ("IfcWall", ""),
    "tuer": ("IfcDoor", "DOOR"), "fenster": ("IfcWindow", "WINDOW"), "zone": ("IfcSpace", "SPACE"), "weg": ("IfcSpace", "INTERNAL"),
    "moebel_weg": ("IfcFurnishingElement", ""), "verschieben": ("IfcFurnishingElement", ""),
    "aufstocken": ("IfcWall", "STANDARD"), "kappen": ("IfcWall", ""),
}
MERKART = {"fenster": "fenster", "tuer": "tuer", "wand_neu": "wand", "raum": "wand"}
VORGABEN = {   # schnelle Antworten auf die Rueckfrage "welche Masse?"
    "fenster": [("bodentief", {"bruestung": 0.0, "hoehe": 2.2}), ("Brüstung 0,60", {"bruestung": 0.6, "hoehe": 1.6}),
                ("Brüstung 1,00", {"bruestung": 1.0, "hoehe": 1.2})],
    "tuer": [("0,885", {"breite": 0.885}), ("1,01", {"breite": 1.01}), ("1,26", {"breite": 1.26})],
    "wand": [("11,5 cm", {"dicke": 0.115}), ("15 cm", {"dicke": 0.15}), ("24 cm", {"dicke": 0.24})],
}


def _lernen(doc, lage_, art, gewicht=1):
    """Mitzaehlen, welche Deutung der Mensch in einer Lage (Form + Regeldeutung) wirklich will."""
    if not lage_ or art == "notiz":
        return
    gelernt = dict(konfig(doc).get("gelernt") or {})
    z = dict(gelernt.get(lage_) or {})
    z[art] = z.get(art, 0) + gewicht
    gelernt[lage_] = z
    konfig_schreiben(doc, "gelernt", gelernt)


def lernen_vergessen(doc):
    """Alles Gelernte und Gemerkte dieses Projekts loeschen."""
    konfig_schreiben(doc, "gelernt", {})
    konfig_schreiben(doc, "merke", {})
    return ["Gelerntes und gemerkte Maße gelöscht"]


def konfig_schreiben(doc, schluessel, wert):
    """Einen Wert dauerhaft in <Projekt>\\rotstift_daten\\konfig.json ablegen (im Selbsttest nur voruebergehend)."""
    v = _vorrang()
    if v.get("ohne_datei"):
        import scriptcontext as sc
        sc.sticky["rotstift_kfg"][schluessel] = wert
        return
    p = os.path.join(ordner(doc), "konfig.json")
    d = {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    d[schluessel] = wert
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)


def _breite_setzen(g, breite):
    """Oeffnung bzw. Abbruch um ihre Mitte auf die Breite (mm) bringen, innerhalb der Wand."""
    w0, w1 = g["w0"], g["w1"]
    lw = math.hypot(w1[0] - w0[0], w1[1] - w0[1])
    if lw < 1:
        return
    dx, dy = (w1[0] - w0[0]) / lw, (w1[1] - w0[1]) / lw
    s = lambda p: (p[0] - w0[0]) * dx + (p[1] - w0[1]) * dy
    m = (s(g["p0"]) + s(g["p1"])) / 2.0
    breite = max(100.0, min(float(breite), lw))
    a = max(0.0, min(m - breite / 2.0, lw - breite)); b = a + breite
    g["p0"] = [round(w0[0] + dx * a), round(w0[1] + dy * a)]
    g["p1"] = [round(w0[0] + dx * b), round(w0[1] + dy * b)]


def _merke_anwenden(v, kfg):
    """Gemerkte Masse auf einen neuen Vorschlag uebertragen. Rueckgabe: True, wenn fuer diese Art etwas gemerkt ist."""
    art = v["art"]; g = v["geo"]
    m = (kfg.get("merke") or {}).get(MERKART.get(art, ""), None)
    if not m:
        return False
    if art == "fenster":
        if "bruestung" in m and "hoehe" in m:
            g["oz"] = [g["z0"] + m["bruestung"], g["z0"] + m["bruestung"] + m["hoehe"]]
        if "breite" in m:
            _breite_setzen(g, m["breite"])
    elif art == "tuer":
        if "breite" in m:
            _breite_setzen(g, m["breite"])
        if "hoehe" in m:
            g["th"] = m["hoehe"]
    elif art in ("wand_neu", "raum"):
        if "dicke" in m:
            g["dicke"] = m["dicke"]
        if "hoehe" in m:
            g["hoehe"] = m["hoehe"]
    return True


def parameter(doc, rid):
    """Einstellbare Masse eines Vorschlags (in Metern) samt Schnellantworten; fuer den Masse-Editor im Fenster."""
    kfg = konfig(doc)
    v = next((x for x in laden(doc)["liste"] if x["id"] == rid), None)
    if v is None or v["status"] != "offen":
        return None
    art = v["art"]; g = v["geo"]; felder = []
    F = lambda key, name, mm: felder.append({"key": key, "name": name, "wert": round(mm / 1000.0, 3)})
    if art in ("tuer", "fenster", "abbruch"):
        F("breite", "Breite" if art != "abbruch" else "Länge", math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1]))
    if art == "fenster":
        z0, z1 = _oz(v, kfg)
        F("bruestung", "Brüstung", z0 - g["z0"]); F("hoehe", "Höhe", z1 - z0)
    elif art == "tuer":
        z0, z1 = _oz(v, kfg)
        F("hoehe", "Höhe", z1 - z0)
    elif art in ("wand_neu", "raum"):
        F("dicke", "Dicke", g["dicke"]); F("hoehe", "Höhe", g["hoehe"])
    ma = MERKART.get(art, "")
    return {"id": rid, "art": art, "name": NAME.get(art, art), "felder": felder,
            "vorgaben": [{"name": n, "werte": w} for n, w in VORGABEN.get(ma, [])],
            "merkbar": bool(ma), "gemerkt": bool((kfg.get("merke") or {}).get(ma)), "offen": bool(v.get("mass_offen")),
            "ifc": IFC.get(art, ("", ""))[0]}


def parameter_setzen(doc, rid, werte, merken=None):
    """Masse (Meter) eines Vorschlags aendern. merken=True: gilt ab jetzt fuer alle weiteren dieser Art,
    merken=False: wieder vergessen (das naechste richtet sich nach dem Strich), None: unveraendert lassen."""
    kfg = konfig(doc); d = laden(doc)
    v = next((x for x in d["liste"] if x["id"] == rid and x["status"] == "offen"), None)
    if v is None:
        return ["%s ist nicht (mehr) offen" % rid]
    art = v["art"]; g = v["geo"]
    mm = dict((k, float(x) * 1000.0) for k, x in (werte or {}).items() if x is not None)
    vorher = json.loads(json.dumps(g))
    if art in ("tuer", "fenster", "abbruch") and "breite" in mm:
        _breite_setzen(g, mm["breite"])
    if art == "fenster":
        z0, z1 = _oz(v, kfg)
        b = mm.get("bruestung", z0 - g["z0"]); h = mm.get("hoehe", z1 - z0)
        b = max(0.0, b); h = max(100.0, min(h, g["z1"] - g["z0"] - b))
        g["oz"] = [g["z0"] + b, g["z0"] + b + h]
    elif art == "tuer" and "hoehe" in mm:
        g["th"] = max(500.0, mm["hoehe"])
    elif art in ("wand_neu", "raum"):
        if "dicke" in mm:
            g["dicke"] = max(20.0, mm["dicke"])
        if "hoehe" in mm:
            g["hoehe"] = max(100.0, mm["hoehe"])
    v.pop("mass_offen", None)
    ma = MERKART.get(art, "")
    if ma and merken is not None:
        merke = dict(kfg.get("merke") or {})
        if merken:
            p = parameter_aus(v, kfg)
            merke[ma] = p
        else:
            merke.pop(ma, None)
        konfig_schreiben(doc, "merke", merke)
    _merken("mass", rid, vorher)
    _vorschau(doc, v, kfg)
    speichern(doc, d); doc.Views.Redraw()
    status("%s: %s%s" % (rid, _titel(v), "  ·  gemerkt" if merken else ""))
    return ["%s jetzt: %s" % (rid, _titel(v))]


def parameter_aus(v, kfg):
    """Die Masse eines Vorschlags in Millimetern, so wie sie gemerkt werden."""
    art = v["art"]; g = v["geo"]
    if art == "fenster":
        z0, z1 = _oz(v, kfg)
        return {"bruestung": round(z0 - g["z0"]), "hoehe": round(z1 - z0)}
    if art == "tuer":
        z0, z1 = _oz(v, kfg)
        return {"breite": round(math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1])), "hoehe": round(z1 - z0)}
    if art in ("wand_neu", "raum"):
        return {"dicke": round(g["dicke"]), "hoehe": round(g["hoehe"])}
    return {}


# ------------------------------------------------------------------------------------------------ Schnittstelle fuer die KI (ueber Rhino-MCP)
def lage(doc):
    """Alle offenen Vorschlaege. Eintraege mit ki = True brauchen die KI (Bild lesen, deuten, nachfragen)."""
    d = laden(doc); _abgleich(doc, d); speichern(doc, d)
    return {"ordner": ordner(doc), "adapter": konfig(doc)["adapter"], "offen": _offene(d),
            "auftraege": [a for a in d.get("auftraege", []) if a["status"] == "offen"],
            "zuletzt": [{"id": v["id"], "art": v["art"], "status": v["status"]} for v in d["liste"][-12:]]}


def sagen(doc, text=None, ids=None):
    """Skizze + Satz: offene Vorschlaege (oder nur die genannten) mit dem Text zu einem Auftrag fuer die KI buendeln."""
    if text is None:
        gs = Rhino.Input.Custom.GetString()
        gs.SetCommandPrompt("Was soll geschehen? (ganzer Satz, Enter)")
        gs.GetLiteralString()
        text = (gs.StringResult() or "").strip()
    if not text:
        return ["kein Text - abgebrochen"]
    meld = []
    if stapel_offen():
        meld = stapel_auswerten(doc)
    d = laden(doc); _abgleich(doc, d)
    kfg = konfig(doc)
    d["zaehler_a"] = d.get("zaehler_a", 0) + 1
    aid = "A%d" % d["zaehler_a"]
    teile = [v for v in d["liste"] if v["status"] == "offen" and v.get("quelle") != "ki" and not v.get("auftrag")
             and (not ids or v["id"] in ids)]
    for v in teile:
        v["auftrag"] = aid; v["ki"] = True
        v["frage"] = "wartet auf KI (%s)" % aid
        _vorschau(doc, v, kfg)
    d.setdefault("auftraege", []).append({"id": aid, "text": text, "status": "offen", "vorschlaege": [v["id"] for v in teile],
                                          "bild": teile[-1].get("bild", "") if teile else "", "zeit": time.strftime("%Y-%m-%d %H:%M")})
    speichern(doc, d); doc.Views.Redraw()
    # Eingebaute KI: ist sie eingerichtet, geht der Auftrag sofort im Hintergrund hinaus; sonst wartet er auf einen Assistenten
    try:
        import rs_ki
        if _vorrang().get("ki_aus"):                 # Selbsttest und Demos schicken nie etwas hinaus
            return meld + ["Auftrag %s angelegt" % aid]
        if rs_ki.bereit()[0] and rs_ki.einstellungen().get("automatisch", True):
            return meld + rs_ki.starten(doc, aid)
        grund = rs_ki.bereit()[1]
    except Exception as ex:
        grund = "%s" % ex
    status("Auftrag %s wartet – %s" % (aid, grund or "in Claude „Rotstift“ sagen"))
    return meld + ["Auftrag %s mit %d Strich-Deutungen liegt bereit. Eingebaute KI: %s. Oder in Claude 'Rotstift' sagen." % (aid, len(teile), grund or "aus")]


def ki_start(doc, aid=None):
    """Den genannten (sonst den juengsten offenen) Auftrag an die eingebaute KI schicken."""
    import rs_ki
    if aid is None:
        offen = [a for a in laden(doc).get("auftraege", []) if a["status"] == "offen"]
        if not offen:
            return ["kein offener Auftrag"]
        aid = offen[-1]["id"]
    return rs_ki.starten(doc, aid)


def ki_takt(doc):
    """Im Takt von Stift und Fenster: eine fertige KI-Antwort anwenden. Billig, solange keine Anfrage laeuft."""
    if not (_zustand().get("ki") or {}).get("lauf"):
        return []
    import rs_ki
    return rs_ki.abholen(doc)


# ------------------------------------------------------------------------------------------------ Rhino-Markup als Zeichenoberflaeche
def markup_lesen(doc):
    """Neue oder geaenderte Rhino-Markups (Befehl Markup) auswerten: Striche -> Vorschau, Kommentar -> Auftrag an die KI.
    Gilt fuer die Ansicht, in der das Markup gerade gespeichert wurde."""
    try:
        M = doc.Markups
    except Exception:
        return ["Dieses Rhino hat kein Markup (ab Rhino 9)"]
    meld = []
    for i in range(M.Count):
        m = M[i]
        if m is None or getattr(m, "IsDeleted", False):
            continue
        key = str(m.Id); stand = m.Modified.ToString("s")
        d = laden(doc)
        if d.setdefault("markups", {}).get(key) == stand:
            continue
        objs = [doc.Objects.FindId(g) for g in list(M.GetObjectIds(i) or [])]
        objs = [o for o in objs if o is not None]
        quelle = "markup:" + key
        alt = [v["id"] for v in d["liste"] if v["status"] == "offen" and v.get("quelle") == quelle]
        d["markups"][key] = stand
        speichern(doc, d)
        if alt:
            verwerfen(doc, alt)                 # Markup wurde ueberarbeitet: alte Deutung ersetzen
        if not objs:
            continue
        view = doc.Views.ActiveView
        if isinstance(view, Rhino.Display.RhinoPageView):
            view = _ansicht(doc)
        z = auswerten(doc, objekte=objs, blick=Blick(view.ActiveViewport, doc), quelle=quelle, bitmap=m.Bitmap)
        meld += ["%s: %s" % (m.Name, x) for x in z]
        text = (m.Comments or "").strip()
        if text:
            meld += sagen(doc, text)
    return meld or ["kein neues Markup"]


def _markup_ereignis(sender, e):
    try:
        if str(e.EventType) in ("Added", "Modified"):
            _zustand()["markup"] = time.time()
    except Exception:
        pass


def _markup_leerlauf(sender, e):
    st = _zustand()
    if not st.get("markup") or Rhino.Commands.Command.InCommand() or time.time() - st["markup"] < 0.8:
        return
    doc = Rhino.RhinoDoc.ActiveDoc
    try:
        if int(doc.MarkupMode) != 0:            # noch im Markup-Modus: warten bis gespeichert
            return
    except Exception:
        pass
    st["markup"] = None
    try:
        for z in markup_lesen(doc):
            _sag(z)
    except Exception as ex:
        _sag("Markup: %s" % ex)


def markup_an(doc):
    """Rhinos eigenes Markup als Stift nutzen: nach dem Speichern des Markups deutet Rotstift die Striche."""
    import scriptcontext as sc
    alt = sc.sticky.get("rotstift_markup_handler")
    if alt:
        try:
            Rhino.RhinoDoc.MarkupTableEvent -= alt[0]; Rhino.RhinoApp.Idle -= alt[1]
        except Exception:
            pass
    try:
        h1 = System.EventHandler[Rhino.DocObjects.Tables.MarkupTableEventArgs](_markup_ereignis)
        h2 = System.EventHandler(_markup_leerlauf)
        Rhino.RhinoDoc.MarkupTableEvent += h1; Rhino.RhinoApp.Idle += h2
        sc.sticky["rotstift_markup_handler"] = (h1, h2)
    except Exception as ex:
        return "Markup nicht verfügbar: %s" % ex
    _ebenen(doc)
    return "Rhino-Markup: zeichnen, Kommentar eintragen, speichern - Rotstift deutet es danach."


def erledigt(doc, aid, antwort=""):
    """KI meldet einen Auftrag als bearbeitet (die Vorschlaege daraus bleiben bis RsOk / RsNein offen)."""
    d = laden(doc); kfg = konfig(doc)
    for a in d.get("auftraege", []):
        if a["id"] == aid:
            a["status"] = "bearbeitet"; a["antwort"] = antwort
    for v in d["liste"]:
        if v.get("auftrag") == aid and v["status"] == "offen":
            v.pop("frage", None); v["ki"] = False
            _vorschau(doc, v, kfg)
    speichern(doc, d); doc.Views.Redraw()
    return aid


def wandgeo_bei(doc, p0, p1):
    """Geometrie-Eintrag fuer Abbruch/Tuer/Fenster auf der Wand, die der Strecke p0-p1 (Grundriss, mm) am naechsten liegt."""
    kfg = konfig(doc); _ACHSE.clear()
    m = ((p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0)
    best = None
    for z in ziele(doc, kfg):
        if z["rolle"] not in ("wand", "glas"):
            continue
        ax = _achse(z); s, t = _st(ax, m[0], m[1])
        ab = abs(t) + max(0.0, ax["s0"] - s, s - ax["s1"])
        if best is None or ab < best[0]:
            best = (ab, z)
    if best is None:
        return None
    z = best[1]; ax = _achse(z)
    geo = _wandgeo(z, _st(ax, p0[0], p0[1])[0], _st(ax, p1[0], p1[1])[0])
    return {"geo": geo, "ziele": [{"id": z["id"], "name": z["name"], "rolle": z["rolle"], "kennung": z["kennung"]}], "abstand": round(best[0])}


def setzen(doc, eintraege):
    """KI legt eigene Vorschlaege als Vorschau an. Eintrag: {art, geo, ziele?, text?, alternativen?, ersetzt?: 'R7'}."""
    kfg = konfig(doc); d = laden(doc); _ebenen(doc)
    ids = []
    for e in eintraege:
        d["zaehler"] += 1
        v = {"id": "%s%d" % (kfg.get("praefix", "R"), d["zaehler"]), "art": e["art"], "alternativen": e.get("alternativen", []), "geo": e.get("geo", {}),
             "ziele": e.get("ziele", []), "text": e.get("text", ""), "sicher": e.get("sicher", 0.5), "status": "offen",
             "quelle": "ki", "zeit": time.strftime("%Y-%m-%d %H:%M")}
        if v["art"] in ("wand_neu", "raum", "weg"):
            v["geo"].setdefault("dicke", kfg["wand_dicke"])
            v["geo"].setdefault("hoehe", _hoehe([z for z in ziele(doc, kfg) if z["rolle"] == "wand"], kfg))
        if e.get("ersetzt"):
            for w in d["liste"]:
                if w["id"] == e["ersetzt"] and w["status"] == "offen":
                    w["status"] = "gedeutet"; w["durch"] = v["id"]; _vorschau_weg(doc, w["id"])
        d["liste"].append(v); _vorschau(doc, v, kfg); ids.append(v["id"])
    speichern(doc, d); doc.Views.Redraw()
    return ids


def frage(doc, rid, text):
    """Rueckfrage der KI sichtbar an den Vorschlag haengen."""
    kfg = konfig(doc); d = laden(doc)
    for v in d["liste"]:
        if v["id"] == rid and v["status"] == "offen":
            v["frage"] = text; _vorschau(doc, v, kfg)
    speichern(doc, d); doc.Views.Redraw()
    return rid


# ------------------------------------------------------------------------------------------------ Einrichten
BEFEHLE = {
    "Rotstift": ("stift", ""),
    "RsBlau": ("stift_blau", ""),
    "RsGruen": ("stift_gruen", ""),
    "RsOrange": ("stift_orange", ""),
    "RsMarkup": ("markup_an", "_Markup"),
    "RsMarkupLesen": ("markup_lesen", ""),
    "RsTest": ("selbsttest", ""),
    "RsSag": ("sagen", ""),
    "RsPanel": ("fenster", ""),
    "RsOk": ("annehmen", ""),
    "RsNein": ("verwerfen", ""),
    "RsAnders": ("anders", ""),
    "RsZurueck": ("zurueck", ""),
    "RsRueck": ("rueckgaengig", ""),
    "RsLeer": ("alles_loeschen", ""),
}
BEFEHLE.update({"RsIfcExport": ("ifc_export", ""), "RsIfcImport": ("ifc_import", "")})
ALTE_BEFEHLE = ("RsAus", "RsLesen", "RsText")


def selbsttest(doc):
    """Alle Grundfunktionen an einer Probeszene abseits des Modells pruefen (Befehl RsTest)."""
    import rs_test
    return rs_test.lauf(doc)


def ifc_export(doc, pfad=None):
    """Sichtbare Bauteile als IFC-4-Datei neben das Modell schreiben (Befehl RsIfcExport)."""
    import rs_ifc
    status("IFC wird geschrieben …")
    try:
        r = rs_ifc.exportieren(doc, pfad)
    except Exception as ex:
        status("IFC: %s" % ex)
        return ["IFC-Export fehlgeschlagen: %s" % ex]
    status("IFC geschrieben: %d Bauteile" % r["bauteile"])
    return ["IFC geschrieben: %s (%d Bauteile, %d kB)" % (r["pfad"], r["bauteile"], r["kb"]),
            "Klassen: " + ", ".join("%s %d" % kv for kv in sorted(r["klassen"].items()))]


def ifc_import(doc, pfad=None):
    """IFC-Datei waehlen und als Bauteile mit IFC-Klassen ins Modell holen (Befehl RsIfcImport)."""
    import rs_ifc
    if not pfad:
        dlg = Rhino.UI.OpenFileDialog()
        dlg.Filter = "IFC (*.ifc)|*.ifc"
        dlg.Title = "IFC-Datei für Rotstift öffnen"
        if not dlg.ShowOpenDialog():
            return ["IFC-Import abgebrochen"]
        pfad = dlg.FileName
    status("IFC wird gelesen …")
    try:
        r = rs_ifc.importieren(doc, pfad)
    except Exception as ex:
        status("IFC: %s" % ex)
        return ["IFC-Import fehlgeschlagen: %s" % ex]
    status("IFC gelesen: %d Bauteile" % r["bauteile"])
    return ["IFC gelesen: %d Bauteile aus %s" % (r["bauteile"], os.path.basename(pfad)),
            "Klassen: " + ", ".join("%s %d" % kv for kv in sorted(r["klassen"].items()))]


def fenster(doc):
    """Stiftfenster mit Knoepfen zeigen (Befehl RsPanel)."""
    import rs_panel
    al = Rhino.ApplicationSettings.CommandAliasList
    makro = al.GetMacro("Rotstift") if al.IsAlias("Rotstift") else ""
    if "stift.py" not in makro or "_Sketch" in makro:      # Alias aus einer aelteren Fassung (startete Rhinos Sketch mit Objektfang)
        einrichten(doc)
    markup_an(doc)                # Rhino-Markups werden ab jetzt nach dem Speichern automatisch gedeutet
    return rs_panel.zeigen(doc)


def einrichten(doc):
    """Ebenen, Befehlsdateien und Aliase anlegen."""
    _ebenen(doc)
    bo = os.path.join(HIER, "befehle")
    os.makedirs(bo, exist_ok=True)
    al = Rhino.ApplicationSettings.CommandAliasList
    # Jede Befehlsdatei laedt zuerst alle Module neu, deren Datei sich geaendert hat. Rhino haelt Module je
    # Skriptumgebung im Speicher; ohne das liefe nach einem Update noch der alte Stand.
    kopf = ("#! python3\nimport sys, os, importlib\nP = r\"%s\"\nif P not in sys.path: sys.path.insert(0, P)\n"
            "import Rhino\n"
            "for _n in (\"geste\", \"rotstift\", \"adapter_direkt\", \"adapter_leo16\", \"rs_stift\", \"rs_ifc\", \"rs_ki\", \"rs_ki_claude\", \"rs_ki_openai\", \"rs_erkenner\", \"rs_test\"%s):\n"
            "    _m = sys.modules.get(_n)\n"
            "    _ok = True\n"
            "    if _m is not None and os.path.getmtime(_m.__file__) > getattr(_m, \"_geladen\", 0):\n"
            "        try:\n"
            "            importlib.reload(_m)\n"
            "        except Exception as _ex:\n"
            "            _ok = False\n"
            "            Rhino.RhinoApp.WriteLine(\"[Rotstift] Modul %%s nicht neu geladen: %%s\" %% (_n, _ex))\n"
            "    if _ok and _n in sys.modules: sys.modules[_n]._geladen = os.path.getmtime(sys.modules[_n].__file__)\n"
            "import rotstift\nrotstift._geladen = os.path.getmtime(rotstift.__file__)\n")

    def datei(name, funktion):
        pfad = os.path.join(bo, name + ".py")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(kopf % (HIER, ", \"rs_panel\"" if funktion == "fenster" else "")
                    + "r = rotstift.%s(Rhino.RhinoDoc.ActiveDoc)\n" % funktion
                    + "for z in ([r] if isinstance(r, str) else (r or [])): Rhino.RhinoApp.WriteLine('[Rotstift] ' + z)\n")
        return pfad
    for alias, (funktion, danach) in BEFEHLE.items():
        pfad = datei(funktion, funktion)
        makro = ('! _-RunPythonScript "%s" %s' % (pfad, danach)).strip()
        if al.IsAlias(alias):
            al.SetMacro(alias, makro)
        else:
            al.Add(alias, makro)
    # Dateien aus aelteren Fassungen leiten auf die neuen Funktionen um (falls irgendwo noch ein alter Alias steht)
    for altname, neu in (("an", "stift"), ("an_blau", "stift_blau"), ("an_gruen", "stift_gruen"), ("an_orange", "stift_orange"),
                         ("auswerten", "stapel_auswerten"), ("aus", "stapel_weg")):
        datei(altname, neu)
    for alt in ALTE_BEFEHLE:
        if al.IsAlias(alt):
            al.Delete(alt)
    ueberlagerung_an()
    return "Rotstift eingerichtet: %s" % ", ".join(BEFEHLE)
