# -*- coding: utf-8 -*-
"""Rotstift-Adapter "direkt": baut angenommene Vorschlaege unmittelbar im Rhino-Dokument.

Neues kommt auf "Rotstift::Neu ...", Abgebrochenes bleibt gelb auf "Rotstift::Abbruch" stehen
(Ebene ausblenden = Zustand nachher). Alles in einem Rueckgaengig-Schritt.
"""
import System
import Rhino
from Rhino.Geometry import Brep, Extrusion, Point3d, Transform, Vector3d

E_NEU_WAND = "Rotstift::Neu Wand"
E_NEU_GLAS = "Rotstift::Neu Glas"
E_ABBRUCH = "Rotstift::Abbruch"
E_ZONE = "Rotstift::Zone"
E_KURVE = "Rotstift::Kurven"


E_ERSETZT = "Rotstift::Ersetzt"          # ausgeblendet: Originale geteilter Waende, damit sich jedes Bauen zuruecknehmen laesst
WIEDER_OFFEN = True                      # nach dem Zuruecknehmen ist der Vorschlag wieder offen (Vorschau kommt zurueck)

# Jedes Bauen hinterlaesst Marken an den Objekten, daraus wird es wieder zurueckgenommen (unabhaengig von Rhinos Strg+Z,
# auch nach dem Speichern und Wiederoeffnen):
#   rs.bau = <Kennung>             dieses Objekt hat der Vorschlag hinzugefuegt -> beim Zuruecknehmen loeschen
#   rs.ersetzt_durch = <Kennung>   dieses Original hat der Vorschlag ersetzt (liegt ausgeblendet) -> zurueckholen
#   rs.geaendert = <Kennung>       nur Ebene/Status geaendert (Abbruch ganz, Moebel weg) -> rs.vorher.* zurueckschreiben
VORHER = ("rs.vorher.ebene", "rs.vorher.farbe", "rs.vorher.status", "rs.vorher.ifc")


def _attr(doc, rs, ebene, farbe, v, ifc=None, status=None):
    a = Rhino.DocObjects.ObjectAttributes()
    a.LayerIndex = rs._ebene(doc, ebene, farbe)
    a.SetUserString("rs.id", v["id"])
    a.SetUserString("rs.bau", v["id"])
    if ifc:
        a.SetUserString("IfcClass", ifc)                      # IFC 4: Klasse, Typ und Status als Attribute am Bauteil
        typ = rs.IFC.get(v["art"], ("", ""))[1] if rs.IFC.get(v["art"], ("",))[0] == ifc else ""
        if typ:
            a.SetUserString("PredefinedType", typ)
        a.SetUserString("IfcName", v.get("text") or rs.NAME.get(v["art"], v["art"]))
    if status:
        a.SetUserString("Status", status)                     # Pset_*Common.Status: NEW / EXISTING / DEMOLISH
    return a


def _abbruch_attr(doc, rs, o, v, neu=False):
    """Attribute fuer Abgebrochenes. neu=True: ein neu hinzugefuegtes Abbruchstueck; sonst wird das Objekt selbst umgehaengt
    und merkt sich, wie es vorher war."""
    a = o.Attributes.Duplicate()
    for k in ("rs.bau", "rs.ersetzt_durch", "rs.geaendert") + VORHER:
        a.DeleteUserString(k)
    if neu:
        a.SetUserString("rs.bau", v["id"])
    else:
        a.SetUserString("rs.geaendert", v["id"])
        a.SetUserString("rs.vorher.ebene", doc.Layers[o.Attributes.LayerIndex].FullPath)
        a.SetUserString("rs.vorher.farbe", str(int(o.Attributes.ColorSource)))
        a.SetUserString("rs.vorher.status", o.Attributes.GetUserString("Status") or "-")
        a.SetUserString("rs.vorher.ifc", o.Attributes.GetUserString("IfcClass") or "-")
    a.LayerIndex = rs._ebene(doc, E_ABBRUCH, rs.FARBE["Abbruch"])
    a.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromLayer
    a.SetUserString("Status", "DEMOLISH"); a.SetUserString("rs.id", v["id"])
    if not a.GetUserString("IfcClass"):          # Modell ohne IFC-Angaben: Klasse eintragen, sonst fehlte der Abbruch im IFC-Export
        a.SetUserString("IfcClass", "IfcFurniture" if v["art"] == "moebel_weg" else "IfcWall")
    return a


def _marken(doc):
    """Alle Objekte (auch ausgeblendete) mit einer Rotstift-Baumarke: {Kennung: {"bau": [...], "ersetzt": [...], "geaendert": [...]}}."""
    out = {}
    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = True; s.IncludeLights = False; s.IncludeGrips = False
    for o in doc.Objects.GetObjectList(s):
        a = o.Attributes
        if a.UserStringCount == 0:
            continue
        for key, name in (("rs.bau", "bau"), ("rs.ersetzt_durch", "ersetzt"), ("rs.geaendert", "geaendert")):
            w = a.GetUserString(key)
            if w:
                out.setdefault(w, {"bau": [], "ersetzt": [], "geaendert": []})[name].append(o)
    return out


def zurueck(doc, kfg, rs, rid):
    """Einen gebauten Vorschlag aus dem Modell nehmen. Rueckgabe: Anzahl der Aenderungen. Wirft, wenn Spaeteres darauf aufbaut."""
    v = next((x for x in rs.laden(doc)["liste"] if x["id"] == rid), None)
    m = _marken(doc).get(rid, {"bau": [], "ersetzt": [], "geaendert": []})
    spaeter = sorted(set(o.Attributes.GetUserString("rs.ersetzt_durch") for o in m["bau"] if o.Attributes.GetUserString("rs.ersetzt_durch")))
    if spaeter:
        raise Exception("darauf baut %s auf – erst das zurücknehmen" % ", ".join(spaeter))
    n = 0
    for o in m["bau"]:
        if doc.Objects.Delete(o.Id, True):
            n += 1
    for o in m["ersetzt"]:                       # Original der geteilten Wand zurueck auf seine Ebene
        a = o.Attributes.Duplicate()
        i = doc.Layers.FindByFullPath(a.GetUserString("rs.vorher.ebene") or "", -1)
        if i >= 0:
            a.LayerIndex = i
        for k in ("rs.ersetzt_durch", "rs.vorher.ebene"):
            a.DeleteUserString(k)
        if doc.Objects.ModifyAttributes(o, a, True):
            n += 1
    for o in m["geaendert"]:                     # Abbruch ganz / Moebel weg: Ebene, Farbe, Status wie vorher
        a = o.Attributes.Duplicate()
        i = doc.Layers.FindByFullPath(a.GetUserString("rs.vorher.ebene") or "", -1)
        if i >= 0:
            a.LayerIndex = i
        try:
            a.ColorSource = System.Enum.ToObject(Rhino.DocObjects.ObjectColorSource, int(a.GetUserString("rs.vorher.farbe") or 0))
        except Exception:
            pass
        st = a.GetUserString("rs.vorher.status")
        if st and st != "-":
            a.SetUserString("Status", st)
        else:
            a.DeleteUserString("Status")
        if a.GetUserString("rs.vorher.ifc") == "-":
            a.DeleteUserString("IfcClass")
        for k in ("rs.geaendert", "rs.id") + VORHER:
            a.DeleteUserString(k)
        if doc.Objects.ModifyAttributes(o, a, True):
            n += 1
    if v is not None and v["art"] == "verschieben":
        g = v["geo"]
        t = Transform.Translation(Vector3d(-g["vektor"][0], -g["vektor"][1], 0))
        for oid in v.get("verschoben", []):
            if doc.Objects.Transform(System.Guid(oid), t, True) != System.Guid.Empty:
                n += 1
        v.pop("verschoben", None)
    return n


def _wand_an_ort(doc, g, kfg, rs):
    """Die Wand wurde inzwischen geteilt (neue Kennung): das Stueck suchen, das an der Stelle steht."""
    m = Point3d((g["p0"][0] + g["p1"][0]) / 2.0, (g["p0"][1] + g["p1"][1]) / 2.0, g["z0"] + 1000.0)
    for z in rs.ziele(doc, kfg):
        if z["rolle"] in ("wand", "glas") and z["bb"].Contains(m) and isinstance(z["geo"], Brep) \
                and z["geo"].IsSolid and z["geo"].IsPointInside(m, 1.0, False):
            return doc.Objects.FindId(System.Guid(z["id"]))
    return None


def bauen(doc, v, kfg, rs):
    art = v["art"]; g = v["geo"]; bz = kfg["boden_z"]
    tol = doc.ModelAbsoluteTolerance

    if art in ("wand_neu", "raum"):
        pts = g["punkte"] + ([g["punkte"][0]] if art == "raum" else [])
        a = _attr(doc, rs, E_NEU_WAND, rs.FARBE["Neu"], v, "IfcWall", "NEW")
        n = 0
        for i in range(len(pts) - 1):
            b = rs.kasten(pts[i], pts[i + 1], g["dicke"], bz, bz + g["hoehe"], g["dicke"] / 2.0 if len(pts) > 2 else 0)
            if b is not None:
                doc.Objects.AddBrep(b, a); n += 1
        return "%d Wandstück(e), %d mm, Höhe %.2f m" % (n, g["dicke"], g["hoehe"] / 1000.0)

    if art == "aufstocken":
        b = rs.kasten(g["w0"], g["w1"], g["dicke"], g["z1"], g["z1_neu"])
        if b is None:
            raise Exception("Wand zu kurz")
        doc.Objects.AddBrep(b, _attr(doc, rs, E_NEU_WAND, rs.FARBE["Neu"], v, "IfcWall", "NEW"))
        return "Wand um %.2f m erhöht" % ((g["z1_neu"] - g["z1"]) / 1000.0)

    if art == "kurve":
        a = _attr(doc, rs, E_KURVE, rs.FARBE["Kurve"], v)
        n = 0
        for c in rs.kurven(v):
            if doc.Objects.AddCurve(c, a) != System.Guid.Empty:
                n += 1
        if n == 0:
            raise Exception("keine Kurve entstanden")
        return "%d Kurve(n) auf %s" % (n, E_KURVE)

    if art in ("abbruch", "abbruch_ganz", "tuer", "fenster", "kappen"):
        o = doc.Objects.FindId(System.Guid(g["wand"]))
        if o is not None and o.Attributes.GetUserString("rs.ersetzt_durch"):
            o = None                             # dieses Original ist schon geteilt und liegt beiseite: das Stueck an der Stelle nehmen
        o = o or _wand_an_ort(doc, g, kfg, rs)
        if o is None:
            raise Exception("Wand nicht mehr vorhanden")
        if o.IsLocked:
            raise Exception("Wand ist gesperrt (Objekt oder Ebene) – erst entsperren")
        if art == "abbruch_ganz":
            doc.Objects.ModifyAttributes(o, _abbruch_attr(doc, rs, o, v), True)
            return "ganze Wand auf Abbruch"
        if art == "abbruch":
            z0, z1 = g["z0"] - 10, g["z1"] + 10
        elif art == "kappen":
            z0, z1 = g["z1_neu"], g["z1"] + 10
        else:
            z0, z1 = rs._oz(v, kfg)
            if art == "tuer":
                z0 -= 10
        schneider = rs.kasten(g["p0"], g["p1"], g["dicke"] + 200, z0, z1)
        geo = o.Geometry
        brep = geo.ToBrep() if isinstance(geo, Extrusion) else geo
        if not isinstance(brep, Brep) or schneider is None:
            raise Exception("Bauteil lässt sich nicht schneiden")
        weg = Brep.CreateBooleanIntersection(brep, schneider, tol)
        if weg is None or len(weg) == 0:
            raise Exception("Schnitt trifft die Wand nicht")
        rest = Brep.CreateBooleanDifference(brep, schneider, tol)
        if rest is None:
            raise Exception("Wand ließ sich nicht teilen (kein geschlossener Körper?)")
        bleibt = o.Attributes.Duplicate(); bleibt.SetUserString("Status", "EXISTING_MODIFIED")
        bleibt.SetUserString("rs.bau", v["id"])
        ab = _abbruch_attr(doc, rs, o, v, neu=True)
        if art in ("tuer", "fenster"):
            # der Ausschnitt einer Oeffnung ist auch Abbruch, wuerde in 3D aber die Oeffnung zustellen: eigene, ausgeblendete Ebene
            ab.LayerIndex = rs._ebene(doc, E_ABBRUCH + "::Öffnungen", rs.FARBE["Abbruch"], False)
        for b in rest:
            doc.Objects.AddBrep(b, bleibt)
        for b in weg:
            doc.Objects.AddBrep(b, ab)
        # Das Original nicht loeschen, sondern ausgeblendet aufheben: so laesst sich das Bauen jederzeit zuruecknehmen
        alt = o.Attributes.Duplicate()
        alt.SetUserString("rs.ersetzt_durch", v["id"])
        alt.SetUserString("rs.vorher.ebene", doc.Layers[o.Attributes.LayerIndex].FullPath)
        alt.LayerIndex = rs._ebene(doc, E_ERSETZT, (140, 140, 140), False)
        if not doc.Objects.ModifyAttributes(o, alt, True):
            raise Exception("Original ließ sich nicht beiseitelegen")
        if art in ("fenster", "tuer"):
            import math
            breite = math.hypot(g["p1"][0] - g["p0"][0], g["p1"][1] - g["p0"][1])
            hoehe = z1 - (z0 + 10 if art == "tuer" else z0)
            fuell = rs.kasten(g["p0"], g["p1"], 24.0 if art == "fenster" else 40.0, z0 + (10 if art == "tuer" else 0), z1)
            at = _attr(doc, rs, E_NEU_GLAS, rs.FARBE["Öffnung"], v, "IfcWindow" if art == "fenster" else "IfcDoor", "NEW")
            at.SetUserString("OverallWidth", str(round(breite))); at.SetUserString("OverallHeight", str(round(hoehe)))
            doc.Objects.AddBrep(fuell, at)
        if art == "kappen":
            return "Wand auf %.2f m gekappt, der Rest steht gelb als Abbruch" % ((g["z1_neu"] - g["z0"]) / 1000.0)
        return "%s in Wand geschnitten" % rs.NAME[art]

    if art == "moebel_weg":
        n = 0
        for z in v["ziele"]:
            o = doc.Objects.FindId(System.Guid(z["id"]))
            if o is not None:
                if doc.Objects.ModifyAttributes(o, _abbruch_attr(doc, rs, o, v), True):
                    n += 1
        if n == 0:
            raise Exception("kein Stück geändert (gelöscht oder gesperrt?)")
        return "%d Stück auf Abbruch" % n

    if art == "verschieben":
        t = Transform.Translation(Vector3d(g["vektor"][0], g["vektor"][1], 0))
        n = 0
        v["verschoben"] = []
        for z in v["ziele"]:
            if doc.Objects.Transform(System.Guid(z["id"]), t, True) != System.Guid.Empty:
                n += 1; v["verschoben"].append(z["id"])
        if n == 0:
            raise Exception("kein Stück verschoben (gelöscht oder gesperrt?)")
        return "%d Stück verschoben" % n

    if art in ("zone", "weg"):
        pts = [Point3d(p[0], p[1], bz + 5) for p in g["punkte"]]
        if art == "zone":
            pts.append(pts[0])
        a = _attr(doc, rs, E_ZONE, rs.FARBE["Weg"], v)
        a.Name = v.get("text") or rs.NAME[art]
        doc.Objects.AddPolyline(pts, a)
        return rs.NAME[art]

    raise Exception("Art '%s' kann der Adapter nicht bauen" % art)
