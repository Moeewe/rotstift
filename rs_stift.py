# -*- coding: utf-8 -*-
"""Rotstift - der Stift (Befehl Rotstift).

Eigener Freihandstift statt Rhinos Sketch:
  - kein Objektfang, kein Raster, kein Ortho: der Strich folgt nur der Maus bzw. dem Stift
  - dicker Strich, immer im Vordergrund (Ueberlagerung in Bildpunkten, nichts landet als Objekt im Dokument)
  - mehrere Striche hintereinander; nach der Pause wird gedeutet, der Stift bleibt in der Hand
  - Ansicht drehen und zoomen geht waehrenddessen wie gewohnt (rechte Maustaste, Mausrad)

Tasten:  Esc = offene Striche verwerfen, zweites Esc = Stift weglegen · Enter = sofort deuten
Optionen in der Befehlszeile:  Zurueck (letzter Schritt)  Loeschen (alles Offene)
"""
import time

import System
import Rhino
from Rhino.Input import GetResult

import rotstift


def _px(e):
    w = e.WindowPoint
    return (float(w.X), float(w.Y))


def lauf(doc, farbe=None):
    st = rotstift._zustand()
    if farbe:
        st["farbe"] = farbe
    if st.get("stift") and time.time() - st.get("stift_zeit", 0) < 5.0:
        return "Stift ist schon an (Farbe %s)" % st["farbe"]
    st["stift_zeit"] = time.time()                   # (ein nach einem Fehler haengengebliebenes "an" ohne Lebenszeichen zaehlt nicht)
    kfg = rotstift.konfig(doc)
    pause = float(kfg.get("pause", 1.5))
    rotstift.ueberlagerung_an()
    st["stift"] = True; st["live"] = None
    rotstift.status("Stift an – einfach im Modell zeichnen")

    def fertig():
        live = st.get("live")
        st["live"] = None
        if not live:
            return
        px = live["px"]
        weg = sum(abs(px[i + 1][0] - px[i][0]) + abs(px[i + 1][1] - px[i][1]) for i in range(len(px) - 1))
        if len(px) < 2 or weg < 6:                   # nur ein Klick, kein Strich: liegt er auf einem Schild, dessen Menue zeigen
            rid = rotstift.schild_bei(live["vid"], px[0][0], px[0][1])
            if rid:
                st["schild_klick"] = rid
            return
        for z in rotstift.strich_dazu(doc, live["vp"], px, live["farbe"]):
            rotstift._sag(z)
        n = rotstift.stapel_offen()
        rotstift.status("%d Strich%s – Pause zum Deuten" % (n, "" if n == 1 else "e"))

    def zeiger(e):
        """Wo der Zeiger wirklich steht. Beim Aufsetzen eines Stifts (oder einem schnellen Sprung der Maus) meldet
        Rhino sonst noch die alte Stelle, und der Strich bekaeme einen Schweif von dort."""
        try:
            s = Rhino.UI.MouseCursor.Location
            c = e.Viewport.ParentView.ScreenToClient(s)
            if -5 <= c.X <= e.Viewport.Size.Width + 5 and -5 <= c.Y <= e.Viewport.Size.Height + 5:
                return (float(c.X), float(c.Y))
        except Exception:
            pass
        return _px(e)

    def runter(sender, e):
        try:
            st["live"] = {"px": [zeiger(e)], "farbe": st.get("farbe", "rot"), "vid": str(e.Viewport.Id), "vp": e.Viewport}
        except Exception:
            pass

    def bewegt(sender, e):
        try:
            live = st.get("live")
            if live is None:
                return
            if not e.LeftButtonDown and not rotstift._maus_gedrueckt():
                fertig()                             # Taste losgelassen, ohne dass der Befehl es gemeldet hat
                return
            p = _px(e); q = live["px"][-1]
            if abs(p[0] - q[0]) + abs(p[1] - q[1]) >= 1.5:
                live["px"].append(p)
                # Ansicht neu zeichnen, damit der Strich mitwaechst (hoechstens 30-mal je Sekunde; bei schweren
                # Modellen passt sich der Abstand an die Zeichendauer an, damit die Maus nicht haengt)
                jetzt = time.time()
                if jetzt - live.get("gemalt", 0) >= max(0.033, 1.5 * live.get("dauer", 0)):
                    e.Viewport.ParentView.Redraw()
                    live["dauer"] = time.time() - jetzt
                    live["gemalt"] = time.time()
        except Exception:
            pass

    def dynamisch(sender, e):
        # Der Strich muss schon beim Ziehen zu sehen sein. Die Ueberlagerung (rotstift._zeichne) wird nur bei einem
        # vollen Neuzeichnen der Ansicht aufgerufen; waehrend des Ziehens zeichnet Rhino nur diesen Teil neu.
        try:
            live = st.get("live")
            if live is None or len(live["px"]) < 2 or str(e.Viewport.Id) != live["vid"]:
                return
            c = rotstift.STIFTE.get(live["farbe"], rotstift.STIFTE["rot"])
            col = System.Drawing.Color.FromArgb(c[0], c[1], c[2])
            dicke = float(st.get("dicke", 5.0))
            px = live["px"]
            a = px[0]
            for q in px[1:]:
                e.Display.Draw2dLine(System.Drawing.PointF(a[0], a[1]), System.Drawing.PointF(q[0], q[1]), col, dicke)
                a = q
        except Exception:
            pass

    gp = Rhino.Input.Custom.GetPoint()
    gp.SetCommandPrompt("Rotstift: im Modell zeichnen (Enter = jetzt deuten, Esc = verwerfen / Stift weglegen)")
    for name, wert in (("PermitObjectSnap", False), ("PermitOrthoSnap", False), ("PermitConstraintOptions", False),
                       ("PermitTabMode", False), ("PermitFromOption", False), ("EnableObjectSnapCursors", False),
                       ("EnableSnapToCurves", False), ("EnableDrawLineFromPoint", False), ("EnableTransparentCommands", True),
                       ("AcceptNothing", True)):
        try:
            getattr(gp, name)(wert)
        except Exception:
            pass
    try:
        gp.PermitElevatorMode(0)
    except Exception:
        pass
    try:
        gp.SetCursor(Rhino.UI.CursorStyle.CrossHair)
    except Exception:
        pass
    o_zurueck = gp.AddOption("Zurueck")
    o_loeschen = gp.AddOption("Loeschen")
    gp.MouseDown += runter
    gp.MouseMove += bewegt
    gp.DynamicDraw += dynamisch

    def takt(sender, e):
        """Alle 0,2 s, waehrend der Stift auf Eingabe wartet: Knoepfe des Fensters ausfuehren, nach der Pause deuten.
        Der Stift selbst wird dabei nie unterbrochen (ein langer Strich bleibt ein Strich)."""
        st["stift_zeit"] = time.time()               # Lebenszeichen: bleibt es aus, gilt der Stift als weggelegt
        if st.get("im_takt") or rotstift._maus_gedrueckt():
            return
        if st.get("live") is not None:               # Taste ist oben, der Strich aber nie beendet worden (Fokuswechsel): jetzt abschliessen
            fertig()
        st["im_takt"] = True
        try:
            rid = st.pop("schild_klick", None)
            if rid:
                rotstift.schild_menue(doc, rid)
            for z in rotstift.ki_takt(doc):          # fertige Antwort der eingebauten KI als Vorschau ablegen
                rotstift._sag(z)
            while st.get("aktionen"):
                name, arg = st["aktionen"].pop(0)
                if name in ("aus", "start_markup", "test"):
                    st["nach_stift"] = name if name != "aus" else None
                    st["beenden"] = True
                    Rhino.RhinoApp.SendKeystrokes("", True)      # Enter weckt den wartenden Stift, die Schleife endet dann
                    return
                if name == "start":
                    continue
                try:
                    for z in rotstift.aktion(doc, name, arg):
                        rotstift._sag(z)
                except Exception as ex:
                    rotstift._sag("Fehler: %s" % ex); rotstift.status("Fehler: %s" % ex)
                doc.Views.Redraw()
            b = st.get("stapel")
            if b and b["striche"]:
                v = rotstift._ansicht(doc, b["blick"])
                gedreht = not b["blick"].gleich(v.ActiveViewport)
                if gedreht or time.time() - b.get("zeit", 0) >= pause:
                    for z in rotstift.stapel_auswerten(doc):
                        rotstift._sag(z)
                    doc.Views.Redraw()
        except Exception as ex:
            rotstift._sag("Fehler: %s" % ex); rotstift.status("Fehler: %s" % ex)
        finally:
            st["im_takt"] = False

    import Eto.Forms as ef
    uhr = ef.UITimer(); uhr.Interval = 0.2
    uhr.Elapsed += takt
    st["im_takt"] = False; st["beenden"] = False

    # Der Objektfang des Nutzers bleibt, wie er ist: der Stift arbeitet in Bildpunkten und laesst sich davon nicht ablenken.
    meld = "Stift weggelegt"
    try:
        uhr.Start()
        while True:
            r = gp.Get(True)
            if r == GetResult.Point:
                fertig()
                continue
            if st.get("beenden"):
                break
            if r == GetResult.Option:
                i = gp.OptionIndex()
                for z in (rotstift.rueckgaengig(doc) if i == o_zurueck else rotstift.alles_loeschen(doc)):
                    rotstift._sag(z)
                doc.Views.Redraw()
                continue
            if r == GetResult.Nothing:               # Enter: sofort deuten
                st["live"] = None
                for z in rotstift.stapel_auswerten(doc):
                    rotstift._sag(z)
                doc.Views.Redraw()
                continue
            # Esc (oder Befehl abgebrochen)
            if st.get("live") is not None or rotstift.stapel_offen():
                n = rotstift.stapel_weg(doc)
                rotstift.status("Striche verworfen – Esc legt den Stift weg")
                rotstift._sag("%d offene Strich(e) verworfen" % n)
                if r == GetResult.Cancel:
                    continue
            break
    finally:
        try:
            uhr.Stop()
        except Exception:
            pass
        st["stift"] = False; st["live"] = None; st["beenden"] = False; st["im_takt"] = False
        rotstift.stapel_weg(doc)
        rotstift.status("Bereit")
        doc.Views.Redraw()
    return meld
