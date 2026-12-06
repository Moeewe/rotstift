# r: ifcopenshell
# -*- coding: utf-8 -*-
"""Rotstift - echte IFC-Dateien schreiben und lesen (IFC 4, ueber die freie Bibliothek ifcopenshell).

exportieren(doc, pfad)   alle sichtbaren Bauteile mit IfcClass als IFC-4-Datei (Geometrie als Dreiecksnetz)
importieren(doc, pfad)   IFC-Datei als Bauteile mit IfcClass, Name, Geschoss und Status ins Dokument holen
uebersicht(pfad)         was steht in einer IFC-Datei (Schema, Geschosse, Anzahl je Klasse)

Rhino 9 bringt selbst kein IFC mit. Der Rest von Rotstift laeuft ohne dieses Modul; ifcopenshell wird
beim ersten Aufruf ueber die Zeile "# r: ifcopenshell" von Rhino nachgeladen.
"""
import os

import Rhino
import System
from Rhino.Geometry import Brep, Extrusion, Mesh, MeshingParameters, Point3d, Transform

STATUS = ("NEW", "EXISTING", "DEMOLISH", "TEMPORARY", "OTHER", "NOTKNOWN", "UNSET")     # PEnum_ElementStatus
STATUS_AUS = {"EXISTING_MODIFIED": "EXISTING"}
KOPF = ("IfcClass", "IfcName", "IfcLongName", "IfcObjectType", "IfcPredefinedType", "PredefinedType", "IfcBuildingStorey",
        "Status", "OverallWidth", "OverallHeight", "GlobalId")
GLAS = ("IfcWindow", "IfcCurtainWall", "IfcPlate")
ROLLE_IFC = {"wand": "IfcWall", "glas": "IfcWindow", "moebel": "IfcFurniture"}
NICHT = ("Rotstift::Abbruch::Öffnungen", "0 Rotstift::Stift")       # Hilfsebenen, keine Bauteile


def _ios():
    try:
        import ifcopenshell
        import ifcopenshell.api
        import ifcopenshell.guid
    except ImportError:
        raise RuntimeError("ifcopenshell fehlt. Einmal im Rhino-Skripteditor (ScriptEditor) ein Skript mit der ersten Zeile "
                           "'# r: ifcopenshell' ausführen; Rhino lädt die Bibliothek dann nach.")
    return ifcopenshell


def _api(f, _aufruf, **kw):
    import ifcopenshell.api
    return ifcopenshell.api.run(_aufruf, f, **kw)


# ------------------------------------------------------------------------------------------------ Geometrie
def _netz(o):
    """Ein Dreiecksnetz je Bauteil (Bloecke werden aufgeloest). None, wenn das Objekt keinen Koerper hat."""
    teile = []
    if isinstance(o, Rhino.DocObjects.InstanceObject):
        try:
            r = o.Explode(True)
            stuecke, xfs = r[-3], r[-1]
        except Exception:
            return None
        for s, xf in zip(stuecke, xfs):
            g = s.Geometry.Duplicate()
            g.Transform(xf)
            teile.append(g)
    else:
        teile.append(o.Geometry)
    m = Mesh()
    for g in teile:
        if isinstance(g, Extrusion):
            g = g.ToBrep()
        if isinstance(g, Brep):
            for t in (Mesh.CreateFromBrep(g, MeshingParameters.FastRenderMesh) or []):
                m.Append(t)
        elif isinstance(g, Mesh):
            m.Append(g)
    if m.Faces.Count == 0:
        return None
    m.Faces.ConvertQuadsToTriangles()
    m.Vertices.CombineIdentical(True, True)
    m.Compact()
    return m


def _guid(o, vergeben=None):
    """GlobalId des Bauteils: die aus einem IFC-Import mitgebrachte bleibt erhalten (Rundlauf mit Revit/Archicad),
    sonst stabil aus der Rhino-Kennung. Doppelte (kopierte Objekte) bekommen die aus der Rhino-Kennung."""
    alt = o.Attributes.GetUserString("GlobalId") or ""
    if len(alt) == 22 and (vergeben is None or alt not in vergeben):
        gid = alt
    else:
        gid = _ios().guid.compress(o.Id.ToString("N"))
    if vergeben is not None:
        vergeben.add(gid)
    return gid


# ------------------------------------------------------------------------------------------------ Schreiben
def exportieren(doc, pfad=None, nur_rotstift=False, auch_versteckte=False):
    """Schreibt die sichtbaren Bauteile mit IfcClass als IFC 4. Rueckgabe: Bericht (dict)."""
    ios = _ios()
    import ifcopenshell.util.pset
    if not pfad:
        basis = os.path.splitext(doc.Path)[0] if doc.Path else os.path.join(os.path.expanduser("~"), "Rotstift")
        pfad = basis + "_rotstift.ifc"               # eigener Name: eine gelieferte <Modell>.ifc daneben wird nie ueberschrieben
    f = ios.api.run("project.create_file", version="IFC4")
    schema = ios.ifcopenshell_wrapper.schema_by_name("IFC4")
    projekt = _api(f, "root.create_entity", ifc_class="IfcProject", name=os.path.splitext(doc.Name or "Rotstift")[0])
    _api(f, "unit.assign_unit")                                              # Millimeter, m2, m3
    modell = _api(f, "context.add_context", context_type="Model")
    koerper = _api(f, "context.add_context", context_type="Model", context_identifier="Body", target_view="MODEL_VIEW", parent=modell)
    gelaende = _api(f, "root.create_entity", ifc_class="IfcSite", name="Grundstück")
    gebaeude = _api(f, "root.create_entity", ifc_class="IfcBuilding", name=os.path.splitext(doc.Name or "Gebäude")[0])
    _api(f, "aggregate.assign_object", products=[gelaende], relating_object=projekt)
    _api(f, "aggregate.assign_object", products=[gebaeude], relating_object=gelaende)

    mm = Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Millimeters)
    ursprung = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)
    ort = f.createIfcLocalPlacement(None, ursprung)                          # alle Bauteile in Weltkoordinaten
    for x in (gelaende, gebaeude):
        x.ObjectPlacement = ort

    def klasse(name):
        try:
            d = schema.declaration_by_name(name)
            e = d
            while e is not None:
                if e.name() == "IfcProduct":
                    return name if not d.is_abstract() else None
                e = e.supertype()
        except Exception:
            pass
        return None

    s = Rhino.DocObjects.ObjectEnumeratorSettings()
    s.NormalObjects = True; s.LockedObjects = True; s.HiddenObjects = bool(auch_versteckte)
    geschosse, stile, status_gruppen, ohne_koerper, ersetzt = {}, {}, {}, 0, {}
    anzahl = {}
    vergeben = set()
    erkannt = 0
    rollen = {}
    try:
        import rotstift
        try:
            kfg = dict(rotstift.konfig(doc))
        except Exception:
            kfg = dict(rotstift.STANDARD)
        kfg["grasshopper"] = False
        rollen = {z["id"]: z["rolle"] for z in rotstift.ziele(doc, kfg)}
    except Exception:
        pass
    psets =ifcopenshell.util.pset.PsetQto("IFC4")
    common = {}

    def pset_common(cls):
        if cls not in common:
            common[cls] = None
            try:
                for n in psets.get_applicable_names(cls, pset_only=True):
                    if n.startswith("Pset_") and n.endswith("Common"):
                        t = psets.get_by_name(n)
                        if any(p.Name == "Status" for p in (t.HasPropertyTemplates or [])):
                            common[cls] = n
                            break
            except Exception:
                pass
        return common[cls]

    for o in doc.Objects.GetObjectList(s):
        a = o.Attributes
        roh = a.GetUserString("IfcClass")
        if not roh:                                  # keine Klasse am Objekt: was Rotstift selbst erkennt (Ebene, Form)
            roh = ROLLE_IFC.get(rollen.get(str(o.Id)))
            if not roh:
                continue
            erkannt += 1
        if nur_rotstift and not a.GetUserString("rs.id"):
            continue
        lay = doc.Layers[a.LayerIndex]
        if any(lay.FullPath.startswith(n) for n in NICHT) or (not auch_versteckte and not lay.IsVisible):
            continue
        m = _netz(o)
        if m is None:
            ohne_koerper += 1
            continue
        cls = klasse(roh)
        if not cls:
            ersetzt[roh] = ersetzt.get(roh, 0) + 1
            cls = "IfcBuildingElementProxy"
        el = f.create_entity(cls, GlobalId=_guid(o, vergeben), Name=a.GetUserString("IfcName") or a.Name or lay.Name)
        el.ObjectPlacement = ort
        ot = a.GetUserString("IfcObjectType")
        if ot:
            el.ObjectType = ot
        if a.GetUserString("IfcLongName") and hasattr(el, "LongName"):
            el.LongName = a.GetUserString("IfcLongName")
        pt = a.GetUserString("IfcPredefinedType") or a.GetUserString("PredefinedType")
        if pt and hasattr(el, "PredefinedType"):
            try:
                el.PredefinedType = pt
            except Exception:
                try:
                    el.PredefinedType = "USERDEFINED"; el.ObjectType = ot or pt
                except Exception:
                    pass
        for key in ("OverallWidth", "OverallHeight"):
            w = a.GetUserString(key)
            if w and hasattr(el, key):
                try:
                    setattr(el, key, float(w) * mm)
                except Exception:
                    pass
        # Koerper
        pkt = [(float(v.X) * mm, float(v.Y) * mm, float(v.Z) * mm) for v in m.Vertices]
        idx = [(int(t.A) + 1, int(t.B) + 1, int(t.C) + 1) for t in m.Faces]
        netz = f.create_entity("IfcTriangulatedFaceSet", Coordinates=f.create_entity("IfcCartesianPointList3D", CoordList=pkt),
                               Closed=bool(m.IsClosed), CoordIndex=idx)
        rep = f.create_entity("IfcShapeRepresentation", ContextOfItems=koerper, RepresentationIdentifier="Body",
                              RepresentationType="Tessellation", Items=[netz])
        el.Representation = f.create_entity("IfcProductDefinitionShape", Representations=[rep])
        # Farbe
        c = a.DrawColor(doc)
        durch = 0.6 if cls in GLAS else 0.0
        fk = (int(c.R), int(c.G), int(c.B), durch)
        if fk not in stile:
            schatt = f.create_entity("IfcSurfaceStyleShading", SurfaceColour=f.create_entity("IfcColourRgb", None, c.R / 255.0, c.G / 255.0, c.B / 255.0),
                                     Transparency=durch)
            stile[fk] = f.create_entity("IfcSurfaceStyle", Name="Farbe %d-%d-%d" % fk[:3], Side="BOTH", Styles=[schatt])
        f.create_entity("IfcStyledItem", Item=netz, Styles=[stile[fk]])
        # Geschoss, Status, uebrige Attribute
        geschosse.setdefault(a.GetUserString("IfcBuildingStorey") or "EG", []).append((el, m.GetBoundingBox(False).Min.Z * mm))
        st = (a.GetUserString("Status") or "").upper()
        st = STATUS_AUS.get(st, st)
        pc = pset_common(cls)
        if st in STATUS and pc:
            status_gruppen.setdefault((pc, st), []).append(el)
        us = a.GetUserStrings()
        rest = [(k, us.Get(k)) for k in us.AllKeys if k not in KOPF and us.Get(k)]
        if rest:
            props = [f.create_entity("IfcPropertySingleValue", Name=k, NominalValue=f.create_entity("IfcText", str(w))) for k, w in rest]
            ps = f.create_entity("IfcPropertySet", GlobalId=ios.guid.new(), Name="Rotstift_Attribute", HasProperties=props)
            f.create_entity("IfcRelDefinesByProperties", GlobalId=ios.guid.new(), RelatedObjects=[el], RelatingPropertyDefinition=ps)
        anzahl[cls] = anzahl.get(cls, 0) + 1

    if status_gruppen:
        liste = f.create_entity("IfcPropertyEnumeration", Name="PEnum_ElementStatus", EnumerationValues=[f.create_entity("IfcLabel", x) for x in STATUS])
        for (pc, st), els in status_gruppen.items():
            p = f.create_entity("IfcPropertyEnumeratedValue", Name="Status", EnumerationValues=[f.create_entity("IfcLabel", st)], EnumerationReference=liste)
            ps = f.create_entity("IfcPropertySet", GlobalId=ios.guid.new(), Name=pc, HasProperties=[p])
            f.create_entity("IfcRelDefinesByProperties", GlobalId=ios.guid.new(), RelatedObjects=els, RelatingPropertyDefinition=ps)

    for name, els in sorted(geschosse.items(), key=lambda kv: min(z for _, z in kv[1])):
        g = _api(f, "root.create_entity", ifc_class="IfcBuildingStorey", name=name)
        g.ObjectPlacement = ort
        g.Elevation = float(round(min(z for _, z in els)))
        _api(f, "aggregate.assign_object", products=[g], relating_object=gebaeude)
        raeume = [e for e, _ in els if e.is_a("IfcSpatialElement")]
        teile = [e for e, _ in els if not e.is_a("IfcSpatialElement")]
        if teile:
            _api(f, "spatial.assign_container", products=teile, relating_structure=g)
        if raeume:
            _api(f, "aggregate.assign_object", products=raeume, relating_object=g)

    f.write(pfad)
    return {"pfad": pfad, "bauteile": sum(anzahl.values()), "klassen": anzahl, "geschosse": sorted(geschosse),
            "ohne_koerper": ohne_koerper, "erkannt_ohne_klasse": erkannt, "als_proxy": ersetzt, "kb": int(os.path.getsize(pfad) / 1024)}


# ------------------------------------------------------------------------------------------------ Lesen
def uebersicht(pfad):
    ios = _ios()
    f = ios.open(pfad)
    kl = {}
    for e in f.by_type("IfcProduct"):
        if e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcSpace"):
            continue
        kl[e.is_a()] = kl.get(e.is_a(), 0) + 1
    return {"schema": f.schema, "geschosse": [g.Name for g in f.by_type("IfcBuildingStorey")], "klassen": kl,
            "bauteile": sum(kl.values())}


def pruefen(pfad):
    """Schema-Pruefung mit ifcopenshell.validate. Rueckgabe: Liste der Meldungen (leer = in Ordnung)."""
    ios = _ios()
    import ifcopenshell.validate
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ios.open(pfad), log)
    return [str(s.get("message", s))[:300] for s in log.statements]


def _ebene(doc, pfad, farbe=None):
    i = doc.Layers.FindByFullPath(pfad, -1)
    if i >= 0:
        return i
    eltern = System.Guid.Empty
    for k, name in enumerate(pfad.split("::")):
        teil = "::".join(pfad.split("::")[:k + 1])
        i = doc.Layers.FindByFullPath(teil, -1)
        if i < 0:
            l = Rhino.DocObjects.Layer()
            l.Name = name
            l.ParentLayerId = eltern
            if farbe is not None:
                l.Color = farbe
            i = doc.Layers.Add(l)
        eltern = doc.Layers[i].Id
    return i


def importieren(doc, pfad, ebene="IFC", als_koerper=True, versatz=None):
    """Holt eine IFC-Datei ins Dokument. Jedes Bauteil bekommt IfcClass, IfcName, Geschoss, Status und GlobalId als
    Attribute; damit erkennt Rotstift Waende, Fenster, Tueren und Moebel ohne weitere Einstellung."""
    ios = _ios()
    import ifcopenshell.geom
    import ifcopenshell.util.element as ue
    f = ios.open(pfad)
    st = ifcopenshell.geom.settings()
    st.set("use-world-coords", True)
    faktor = Rhino.RhinoMath.UnitScale(Rhino.UnitSystem.Meters, doc.ModelUnitSystem)
    tol = doc.ModelAbsoluteTolerance
    try:
        import ifcopenshell.util.unit
        datei_m = ifcopenshell.util.unit.calculate_unit_scale(f)      # Dateieinheit in Metern
    except Exception:
        datei_m = 0.001
    it =ifcopenshell.geom.iterator(st, f, 1, exclude=("IfcOpeningElement", "IfcSpace"))
    anzahl, ids, netze = {}, [], 0
    if not it.initialize():
        return {"pfad": pfad, "bauteile": 0, "klassen": {}, "ids": []}
    while True:
        sh = it.get()
        el = f.by_id(sh.id)
        v, fl = sh.geometry.verts, sh.geometry.faces
        m = Mesh()
        for i in range(0, len(v), 3):
            m.Vertices.Add(v[i] * faktor, v[i + 1] * faktor, v[i + 2] * faktor)
        for i in range(0, len(fl), 3):
            m.Faces.AddFace(fl[i], fl[i + 1], fl[i + 2])
        if m.Faces.Count:
            m.Normals.ComputeNormals()
            m.Compact()
            if versatz:
                m.Transform(Transform.Translation(versatz[0], versatz[1], versatz[2]))
            cls = el.is_a()
            geo = m
            if als_koerper and m.Faces.Count <= 600:
                try:
                    b = Brep.CreateFromMesh(m, True)
                    if b is not None and b.IsValid:
                        b.MergeCoplanarFaces(tol)
                        geo = b
                except Exception:
                    geo = m
            if geo is m:
                netze += 1
            at = Rhino.DocObjects.ObjectAttributes()
            geschoss = ue.get_container(el)
            gname = geschoss.Name if geschoss is not None and geschoss.Name else ""
            at.LayerIndex = _ebene(doc, "::".join(x for x in (ebene, gname, cls) if x))
            at.Name = el.Name or ""
            at.SetUserString("IfcClass", cls)
            at.SetUserString("GlobalId", el.GlobalId)
            if el.Name:
                at.SetUserString("IfcName", el.Name)
            if gname:
                at.SetUserString("IfcBuildingStorey", gname)
            if getattr(el, "ObjectType", None):
                at.SetUserString("IfcObjectType", el.ObjectType)
            if getattr(el, "PredefinedType", None):
                at.SetUserString("PredefinedType", el.PredefinedType)
            for key in ("OverallWidth", "OverallHeight"):
                if getattr(el, key, None):              # Dateieinheit -> Einheit des Dokuments
                    at.SetUserString(key, str(round(getattr(el, key) * datei_m * faktor, 3)))
            try:
                for pn, werte in ue.get_psets(el).items():
                    if "Status" in werte and pn.startswith("Pset_"):
                        w = werte["Status"]
                        at.SetUserString("Status", w[0] if isinstance(w, (list, tuple)) else str(w))
            except Exception:
                pass
            try:
                mat = sh.geometry.materials[0]
                d = mat.diffuse
                rgb = (d.r(), d.g(), d.b()) if hasattr(d, "r") else tuple(d)[:3]
                at.ObjectColor = System.Drawing.Color.FromArgb(int(rgb[0] * 255), int(rgb[1] * 255), int(rgb[2] * 255))
                at.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromObject
            except Exception:
                pass
            oid = doc.Objects.AddBrep(geo, at) if isinstance(geo, Brep) else doc.Objects.AddMesh(geo, at)
            ids.append(str(oid))
            anzahl[cls] = anzahl.get(cls, 0) + 1
        if not it.next():
            break
    doc.Views.Redraw()
    return {"pfad": pfad, "schema": f.schema, "bauteile": len(ids), "klassen": anzahl, "als_netz": netze, "ids": ids}
