# -*- coding: utf-8 -*-
"""Rotstift - kleine Demo-Szene zum Ausprobieren und Testen (ein Geschoss, vier Raeume, ein paar Moebel)."""
import Rhino
from Rhino.Geometry import BoundingBox, Box, Point3d

import rotstift

WAENDE = ((0, 0, 12000, 200), (0, 7800, 12000, 8000), (0, 0, 200, 8000), (11800, 0, 12000, 8000),
          (5000, 200, 5150, 4500), (5150, 4350, 8000, 4500), (200, 4500, 3000, 4650), (8000, 4350, 8150, 7800))
MOEBEL = ((800, 800, 2400, 1600, 750), (800, 2400, 2400, 3200, 750), (6000, 800, 7800, 1700, 900), (9000, 1000, 9800, 3000, 2000),
          (1000, 5600, 2600, 6600, 750), (6200, 5600, 7400, 6800, 750), (9800, 5400, 10600, 7000, 900))


def szene(doc, leeren=True, schnitt=None):
    """schnitt = Hoehe in mm: Arbeitsschnitt in der Perspektive (Waende wirken abgeschnitten, der Boden ist frei zu sehen)."""
    if doc.ModelUnitSystem != Rhino.UnitSystem.Millimeters:
        doc.AdjustModelUnitSystem(Rhino.UnitSystem.Millimeters, False)
    if leeren:
        for o in list(doc.Objects):
            doc.Objects.Delete(o.Id, True)
    lw = rotstift._ebene(doc, "Demo::Wand", (228, 228, 224))
    lm = rotstift._ebene(doc, "Demo::Möbel", (176, 128, 92))
    lb = rotstift._ebene(doc, "Demo::Boden", (205, 205, 200))

    def kiste(x0, y0, x1, y1, z0, z1, e):
        a = Rhino.DocObjects.ObjectAttributes(); a.LayerIndex = e
        return doc.Objects.AddBrep(Box(BoundingBox(Point3d(x0, y0, z0), Point3d(x1, y1, z1))).ToBrep(), a)
    boden = kiste(-200, -200, 12200, 8200, -200, -1, lb)
    doc.Objects.Lock(boden, True)                      # der Boden soll sich nicht versehentlich greifen lassen
    for w in WAENDE:
        kiste(w[0], w[1], w[2], w[3], 0, 2800, lw)
    for m in MOEBEL:
        kiste(m[0], m[1], m[2], m[3], 0, m[4], lm)
    v = next(x for x in doc.Views.GetStandardRhinoViews() if x.ActiveViewport.IsPerspectiveProjection)
    doc.Views.ActiveView = v
    v.Maximized = True
    vp = v.ActiveViewport
    try:
        vp.DisplayMode = Rhino.Display.DisplayModeDescription.FindByName("Shaded")
    except Exception:
        pass
    vp.SetCameraLocations(Point3d(6000, 3600, 0), Point3d(6000, -5500, 15000))
    if schnitt:
        import System
        from Rhino.Geometry import Plane, Vector3d
        a = Rhino.DocObjects.ObjectAttributes(); a.LayerIndex = rotstift._ebene(doc, "Demo::Schnitt", (150, 150, 150))
        ids = System.Collections.Generic.List[System.Guid](); ids.Add(vp.Id)
        doc.Objects.AddClippingPlane(Plane(Point3d(6000, 4000, float(schnitt)), -Vector3d.ZAxis), 200000, 200000, ids, a)
    v.Redraw()
    return "Demo-Szene: %d Wände, %d Möbel" % (len(WAENDE), len(MOEBEL))
