#! python3
# -*- coding: utf-8 -*-
"""Rotstift einrichten. In Rhino 9: Befehl RunPythonScript, diese Datei waehlen.

Legt die Befehle (RsPanel, Rotstift, RsOk ...) als Aliase an, die auf DIESEN Ordner zeigen.
Den Ordner deshalb vorher an seinen festen Platz legen (z. B. Dokumente/Rotstift), nicht im
Download-Ordner oder in der ZIP-Datei lassen. Nach einem Umzug des Ordners einfach erneut ausfuehren.
"""
import os
import sys

import Rhino


def _ordner():
    try:
        return os.path.dirname(os.path.abspath(__file__))
    except NameError:
        return None


HIER = _ordner()
if not HIER or not os.path.exists(os.path.join(HIER, "rotstift.py")):
    Rhino.RhinoApp.WriteLine("[Rotstift] Ordner nicht gefunden. Bitte die Datei mit RunPythonScript direkt aus dem Rotstift-Ordner starten.")
else:
    if HIER not in sys.path:
        sys.path.insert(0, HIER)
    for _n in [n for n in list(sys.modules) if n in ("rotstift", "geste", "rs_stift", "rs_panel", "adapter_direkt", "rs_ifc",
                                                      "rs_ki", "rs_ki_claude", "rs_ki_openai", "rs_erkenner", "rs_test", "rs_demo")]:
        del sys.modules[_n]                      # frisch aus diesem Ordner laden
    import rotstift
    doc = Rhino.RhinoDoc.ActiveDoc
    Rhino.RhinoApp.WriteLine("[Rotstift] " + rotstift.einrichten(doc))
    Rhino.RhinoApp.WriteLine("[Rotstift] Fertig. Ab jetzt reicht der Befehl RsPanel, um das Rotstift-Fenster zu öffnen.")
