# -*- coding: utf-8 -*-
"""Rotstift - Fenster im Rhino-Stil (Befehl RsPanel).

Jeder Knopf reiht eine Aktion ein. Ist der Stift an, fuehrt er sie selbst aus (man bleibt im Zeichnen),
sonst erledigt es das Fenster, sobald Rhino frei ist.
"""
import os
import time

import System
import Rhino
import Eto.Forms as ef
import Eto.Drawing as ed

import rotstift

HIER = os.path.dirname(os.path.abspath(__file__))
STIFTE = [("Rot", "rot"), ("Blau", "blau"), ("Grün", "grün"), ("Orange", "orange"), ("Schwarz", "schwarz")]
BREITE = 320


# ------------------------------------------------------------------------------------------------ Logo
def logo(groesse=64):
    """Zeichen: ein roter Freihandstrich, der zur geraden Kante mit Eckpunkten wird (Skizze -> Geometrie)."""
    s = float(groesse)
    bmp = ed.Bitmap(groesse, groesse, ed.PixelFormat.Format32bppRgba)
    g = ed.Graphics(bmp)
    try:
        g.AntiAlias = True
        g.FillPath(ed.SolidBrush(ed.Color.FromArgb(38, 40, 44)), ed.GraphicsPath.GetRoundRect(ed.RectangleF(0, 0, s, s), s * 0.2))
        rot = ed.Pen(ed.Color.FromArgb(232, 30, 70), s * 0.11)
        rot.LineCap = ed.PenLineCap.Round; rot.LineJoin = ed.PenLineJoin.Round
        p = ed.GraphicsPath()
        P = lambda x, y: ed.PointF(s * x, s * y)
        p.AddBezier(P(0.16, 0.70), P(0.24, 0.40), P(0.34, 0.84), P(0.42, 0.56))
        p.AddBezier(P(0.42, 0.56), P(0.47, 0.40), P(0.50, 0.50), P(0.54, 0.44))
        g.DrawPath(rot, p)
        weiss = ed.Pen(ed.Color.FromArgb(240, 240, 240), s * 0.055)
        weiss.LineCap = ed.PenLineCap.Square
        g.DrawLine(weiss, P(0.54, 0.44), P(0.84, 0.26))
        k = s * 0.13
        for x, y in ((0.54, 0.44), (0.84, 0.26)):
            g.FillRectangle(ed.SolidBrush(ed.Color.FromArgb(240, 240, 240)), s * x - k / 2, s * y - k / 2, k, k)
    finally:
        g.Dispose()
    return bmp


def _punkt(farbe, groesse=14):
    bmp = ed.Bitmap(groesse, groesse, ed.PixelFormat.Format32bppRgba)
    g = ed.Graphics(bmp)
    try:
        g.AntiAlias = True
        g.FillEllipse(ed.SolidBrush(ed.Color.FromArgb(farbe[0], farbe[1], farbe[2])), 1.0, 1.0, groesse - 2.0, groesse - 2.0)
    finally:
        g.Dispose()
    return bmp


# ------------------------------------------------------------------------------------------------ Ablauf
def _st():
    import scriptcontext as sc
    return sc.sticky.setdefault("rotstift_panel", {"form": None, "uhr": None, "leerlauf": None, "gesehen": None})


def _gewaehlt():
    lb = _st().get("liste")
    try:
        k = lb.SelectedKey if lb is not None else None
    except Exception:
        k = None
    return [k] if k else []


def _starte_stift(farbe):
    rs = rotstift._zustand()
    if rs.get("stift"):
        rotstift.aktion_einreihen("farbe", farbe)
    else:
        rs["farbe"] = farbe
        rotstift.aktion_einreihen("start")


def _leerlauf(sender, e):
    """Wenn Rhino frei und der Stift aus ist: eingereihte Aktionen ausfuehren (auch: den Stift starten)."""
    rs = rotstift._zustand()
    if rs.get("stift") and not Rhino.Commands.Command.InCommand():
        rs["stift"] = False                          # Stift steht auf "an", aber kein Befehl laeuft: nach einem Fehler haengengeblieben
    if rs.get("stift") or Rhino.Commands.Command.InCommand():
        return
    doc = Rhino.RhinoDoc.ActiveDoc
    try:
        nach = rs.pop("nach_stift", None)
        if nach:
            rs.setdefault("aktionen", []).insert(0, (nach, None))
        while rs.get("aktionen"):
            name, arg = rs["aktionen"].pop(0)
            if name == "start":
                # direkt die Befehlsdatei, nicht der Alias: ein Alias aus einer aelteren Fassung startete Rhinos Sketch
                Rhino.RhinoApp.RunScript('! _-RunPythonScript "%s"' % rotstift.os.path.join(rotstift.HIER, "befehle", "stift.py"), False)
                return
            if name == "start_markup":
                Rhino.RhinoApp.RunScript('! _-RunPythonScript "%s" _Markup' % rotstift.os.path.join(rotstift.HIER, "befehle", "markup_an.py"), False)
                return
            if name == "aus":
                continue
            if name == "test":
                rotstift.status("Selbsttest läuft …")
                zeilen = rotstift.selbsttest(doc)
            else:
                zeilen = rotstift.aktion(doc, name, arg)
            for z in zeilen or []:
                Rhino.RhinoApp.WriteLine("[Rotstift] " + z)
            doc.Views.Redraw()
    except Exception as ex:
        rotstift.status("Fehler: %s" % ex)
        Rhino.RhinoApp.WriteLine("[Rotstift] Fenster: %s" % ex)


def _takt(sender, e):
    try:
        rs = rotstift._zustand()
        # Ein Knopf wurde gedrueckt, aber in Rhino laeuft ein fremder Befehl (z. B. Sketch oder Markup): sagen statt schweigen
        if rs.get("aktionen") and not rs.get("stift") and Rhino.Commands.Command.InCommand():
            seit = rs.setdefault("wartet_seit", time.time())
            if time.time() - seit > 0.8:
                rotstift.status("In Rhino läuft noch ein anderer Befehl – dort Esc drücken, dann geht es weiter")
        else:
            rs.pop("wartet_seit", None)
        if not rs.get("stift") and not Rhino.Commands.Command.InCommand():
            for z in rotstift.ki_takt(Rhino.RhinoDoc.ActiveDoc):     # Antwort der eingebauten KI (mit Stift holt der Stift sie ab)
                Rhino.RhinoApp.WriteLine("[Rotstift] " + z)
        if not rs.get("stift") and rs.get("schild_klick"):      # Schild ohne Stift angeklickt (mit Stift zeigt der Stift das Menue)
            rotstift.schild_menue(Rhino.RhinoDoc.ActiveDoc, rs.pop("schild_klick"))
        _anzeige()
        _groesse()                                   # billig; faengt Abschnitte auf, die erst nach dem Zeichnen ihre Hoehe kennen
    except Exception:
        pass


def _zahl(text):
    try:
        return float((text or "").strip().replace(",", "."))
    except Exception:
        return None


def _mass_senden(werte=None):
    st = _st(); p = st.get("mass")
    if not p:
        return
    if werte is None:
        werte = {}
        for i, f in enumerate(p["felder"]):
            roh = st["mass_felder"][i][1].Text
            z = _zahl(roh)
            if z is None or z < 0 or z > 30:         # Meter. "2135" (Millimeter) oder "1,01 m" sind keine gueltige Eingabe
                rotstift.status("„%s“ bei %s: bitte in Metern eintragen, z. B. 2,135" % ((roh or "").strip(), f["name"]))
                return
            werte[f["key"]] = z
    merken = bool(st["mass_merken"].Checked) if p.get("merkbar") else None
    rotstift.aktion_einreihen("mass", (p["id"], werte, merken))
    st["gesehen"] = None


HAUSSCHRIFT = "Space Grotesk"      # Hausschrift; fehlt sie, gilt die Systemschrift
_FAMILIE = []


def _familie():
    """Space Grotesk, wenn installiert, sonst None (= Systemschrift)."""
    if not _FAMILIE:
        fam = None
        try:
            fams = ed.Fonts.AvailableFontFamilies            # Eigenschaft, keine Methode
            for f in (fams() if callable(fams) else fams):
                if f.Name == HAUSSCHRIFT:
                    fam = f
                    break
        except Exception:
            fam = None
        _FAMILIE.append(fam)
    return _FAMILIE[0]


def _schrift(fett=False, groesse=None):
    basis = ed.SystemFonts.Default()
    try:
        fam = _familie() or basis.Family
        gr = groesse or basis.Size
        # normaler Schnitt ohne FontStyle-Argument: "None" heisst je nach Python None_ oder ist nicht erreichbar
        return ed.Font(fam, gr, ed.FontStyle.Bold) if fett else ed.Font(fam, gr)
    except Exception:
        return ed.SystemFonts.Bold() if fett else basis


def _schrift_ueberall(c):
    """Allen Bedienelementen ohne eigene Schrift die Hausschrift geben (nach UseRhinoStyle)."""
    if c is None or _familie() is None:
        return
    try:
        alle = list(c.Children)                       # Eto: alle Nachfahren, auch in Unter-Containern
    except Exception:
        alle = []
    for k in alle:
        try:
            # Typname statt isinstance: Python.NET liefert die Kinder als "Control"
            if k.GetType().Name in ("Button", "Label", "LinkButton", "TextArea", "TextBox", "ListBox", "CheckBox") and k.Tag != "schrift":
                k.Font = _schrift(False)
        except Exception:
            pass


def _fest(c, schrift):
    """Schrift setzen und gegen _schrift_ueberall schuetzen."""
    c.Font = schrift
    c.Tag = "schrift"
    return c


def _grau(l):
    try:
        l.TextColor = ed.SystemColors.DisabledText
    except Exception:
        pass
    return l


def _kopf(text):
    """Mikrolabel: klein, fett, Grossbuchstaben, grau."""
    l = ef.Label(); l.Text = text.upper()
    try:
        _fest(l, _schrift(True, ed.SystemFonts.Default().Size - 2))
    except Exception:
        pass
    return _grau(l)


def _knopf(text, bei_klick, bild=None, tipp=None):
    b = ef.Button()
    b.Text = text
    if bild is not None:
        b.Image = bild
        # nur Bild: mittig im Knopf; Bild + Text: Bild links vom Text
        b.ImagePosition = ef.ButtonImagePosition.Left if text.strip() else ef.ButtonImagePosition.Overlay
    if tipp:
        b.ToolTip = tipp

    def klick(sender, e):
        try:
            bei_klick()
        except Exception as ex:
            rotstift.status("Fehler: %s" % ex)
    b.Click += klick
    return b


def _reihe(*teile):
    t = ef.TableLayout()
    t.Spacing = ed.Size(4, 4)
    zeile = ef.TableRow()
    for x in teile:
        zeile.Cells.Add(ef.TableCell(x, True))
    t.Rows.Add(zeile)
    return t


def _im_ui(fn):
    """fn aus einem Hintergrundfaden auf dem Oberflaechen-Faden ausfuehren."""
    try:
        ef.Application.Instance.AsyncInvoke(System.Action(fn))
    except Exception:
        Rhino.RhinoApp.InvokeOnUiThread(System.Action(fn))


def _im_hintergrund(arbeit):
    import threading
    t = threading.Thread(target=arbeit, name="Rotstift-KI-Test")
    t.daemon = True
    t.start()


def ki_dialog(anzeigen=True):
    """Eingebaute KI einrichten: Anbieter waehlen, Schluessel einfuegen – Adresse und Modell sind hinterlegt.
    Der Schluessel wird beim Einfuegen gespeichert (Windows: verschluesselt im Profil, Mac: Schluesselbund) und sofort
    geprueft. anzeigen=False baut den Dialog nur auf (Selbsttest)."""
    import rs_ki
    e = rs_ki.einstellungen()
    dlg = ef.Dialog()
    dlg.Title = "Rotstift – KI einrichten"
    dlg.Padding = ed.Padding(14)
    dlg.Resizable = False
    B = 380

    anbieter = ef.DropDown()
    for k, v in rs_ki.VORLAGEN.items():
        it = ef.ListItem(); it.Key = k; it.Text = v["name"]
        anbieter.Items.Add(it)
    anbieter.SelectedKey = e["anbieter"]
    holen = ef.LinkButton()
    key = ef.PasswordBox(); key.Width = B
    adresse = ef.TextBox(); adresse.Text = e.get("basis_url") or ""; adresse.Width = B
    adresse.PlaceholderText = "z. B. http://localhost:1234/v1"
    adresse_l = ef.Label(); adresse_l.Text = "Adresse"
    modell = ef.ComboBox(); modell.Width = B
    hat = _grau(ef.Label())
    ja = ef.CheckBox(); ja.Checked = bool(e.get("einwilligung"))
    ja.Text = "Einverstanden: Mit jedem Auftrag gehen der Satz, ein Bild der Ansicht und\ndie Namen und Maße der Bauteile in der Nähe an den gewählten Anbieter."
    auto = ef.CheckBox(); auto.Text = "Aufträge sofort automatisch bearbeiten"; auto.Checked = bool(e.get("automatisch", True))
    ergebnis = ef.Label(); ergebnis.Width = B; ergebnis.Wrap = ef.WrapMode.Word; ergebnis.Text = " "
    paket = None
    lauf = {"nr": 0}
    stand = {"anbieter": e["anbieter"]}             # zu welchem Anbieter das Modellfeld gerade gehoert

    def a():
        return anbieter.SelectedKey or "claude"

    def v():
        return rs_ki.VORLAGEN[a()]

    def anzeigen_anpassen():
        vv = v()
        holen.Text = ("Schlüssel holen: " + vv["holen"].split("//")[-1].rstrip("/")) if vv["holen"] and not vv.get("ohne_schluessel") else (
            "Programm laden: ollama.com" if a() == "ollama" else "")
        holen.Visible = bool(holen.Text)
        key.Enabled = bool(not vv.get("ohne_schluessel") or vv.get("eigen"))
        adresse.Visible = bool(vv.get("eigen")); adresse_l.Visible = bool(vv.get("eigen"))
        if vv.get("ohne_schluessel") and not vv.get("eigen"):
            hat.Text = "Kein Schlüssel nötig"
        else:
            hat.Text = ("✓ Schlüssel gespeichert – zum Ändern einfach neu einfügen" if rs_ki.schluessel(a())
                        else "Schlüssel hier einfügen (⌘V / Strg+V) – wird sofort gespeichert und geprüft")
        modell.Items.Clear()
        for m in vv["modelle"]:
            modell.Items.Add(m)
        modell.Text = rs_ki.modell(rs_ki.einstellungen()) or ""
        stand["anbieter"] = a()
        if paket is not None:
            paket.Visible = vv["art"] == "claude" and not rs_ki.claude_paket_da()

    def sichern():
        ee = rs_ki.einstellungen()
        mm = dict(ee.get("modelle") or {})
        if (modell.Text or "").strip():
            mm[stand["anbieter"]] = modell.Text.strip()
        rs_ki.einstellungen_schreiben({"anbieter": a(), "basis_url": (adresse.Text or "").strip(), "modelle": mm,
                                       "einwilligung": bool(ja.Checked), "automatisch": bool(auto.Checked)})

    def testen():
        sichern()
        lauf["nr"] += 1
        nr = lauf["nr"]
        ee = rs_ki.einstellungen()
        ergebnis.Text = "Prüfe %s …" % v()["name"]
        zeilen = []

        def melden(z):
            zeilen.append(z)

            def zeigen():
                if nr == lauf["nr"]:
                    ergebnis.Text = "\n".join(zeilen) + "\n…"
            _im_ui(zeigen)

        def arbeit():
            try:
                ok, _z = rs_ki.testen(ee, None, melden)
            except Exception as ex:
                ok = False; zeilen.append("✗ %s" % ex)

            def fertig():
                if nr != lauf["nr"]:
                    return
                schluss = "Alles bereit." if ok else "Noch nicht bereit."
                if ok and not ja.Checked:
                    schluss = "Verbindung geht. Zum Benutzen noch „Einverstanden“ ankreuzen."
                ergebnis.Text = "\n".join(zeilen + [schluss])
                modell.Text = rs_ki.modell(rs_ki.einstellungen()) or modell.Text
                anzeigen_anpassen()
            _im_ui(fertig)
        _im_hintergrund(arbeit)

    # Schluessel: speichern, sobald eingefuegt (kurz nach der letzten Aenderung), dann gleich pruefen
    uhr = ef.UITimer(); uhr.Interval = 0.7

    def key_fertig(sender, ev):
        uhr.Stop()
        wert = (key.Text or "").strip()
        if len(wert) < 8:
            return
        try:
            rs_ki.schluessel_setzen(a(), wert)
        except Exception as ex:
            ergebnis.Text = "✗ Schlüssel nicht gespeichert: %s" % ex
            return
        key.Text = ""
        mm = dict(rs_ki.einstellungen().get("modelle") or {}); mm.pop(a(), None)      # neuer Schluessel: Modell neu waehlen
        rs_ki.einstellungen_schreiben({"modelle": mm})
        anzeigen_anpassen()
        testen()
    uhr.Elapsed += key_fertig

    def key_geaendert(sender, ev):
        uhr.Stop()
        if (key.Text or "").strip():
            uhr.Start()
    key.TextChanged += key_geaendert

    def anbieter_gewechselt(sender, ev):
        lauf["nr"] += 1
        sichern()
        anzeigen_anpassen()
        ergebnis.Text = " "
        if rs_ki.schluessel(a()) or (v().get("ohne_schluessel") and not v().get("eigen")):
            testen()
    anbieter.SelectedIndexChanged += anbieter_gewechselt

    def link(sender, ev):
        url = v()["holen"]
        if url:
            try:
                ef.Application.Instance.Open(url)
            except Exception:
                import webbrowser
                webbrowser.open(url)
    holen.Click += link
    ja.CheckedChanged += lambda s, ev: sichern()
    auto.CheckedChanged += lambda s, ev: sichern()

    def paket_laden():
        paket.Enabled = False
        ergebnis.Text = "Lade das Claude-Paket (einmalig, etwa 1 Minute) …"

        def arbeit():
            try:
                ok = rs_ki.claude_paket_installieren()
                text = "✓ Claude-Paket installiert" if ok else "✗ Paket geladen, aber nicht ladbar – Rhino neu starten"
            except Exception as ex:
                ok, text = False, "✗ %s" % ex

            def fertig():
                paket.Enabled = True
                ergebnis.Text = text
                anzeigen_anpassen()
                if ok:
                    testen()
            _im_ui(fertig)
        _im_hintergrund(arbeit)
    paket = _knopf("Paket installieren", paket_laden, tipp="Lädt das offizielle Anthropic-Paket in Rotstifts eigenen Ordner")

    def loeschen():
        rs_ki.schluessel_setzen(a(), "")
        ergebnis.Text = "Schlüssel gelöscht."
        anzeigen_anpassen()

    def schliessen():
        uhr.Stop()
        if (key.Text or "").strip():
            key_fertig(None, None)
        sichern()
        dlg.Close()

    lay = ef.TableLayout(); lay.Spacing = ed.Size(8, 6)

    def zeile(lab, feld):
        l = ef.Label(); l.Text = lab
        lay.Rows.Add(ef.TableRow(ef.TableCell(l), ef.TableCell(feld, True)))
    zeile("Anbieter", anbieter)
    zeile("", holen)
    zeile("Schlüssel", key)
    zeile("", hat)
    lay.Rows.Add(ef.TableRow(ef.TableCell(adresse_l), ef.TableCell(adresse, True)))
    zeile("", ja)
    zeile("Prüfung", ergebnis)
    zeile("", _kopf("Erweitert"))
    zeile("Modell", modell)
    zeile("", auto)
    zeile("", _reihe(_knopf("Erneut testen", testen), paket, _knopf("Schlüssel löschen", loeschen), _knopf("Fertig", schliessen)))
    dlg.Content = lay
    anzeigen_anpassen()
    try:
        Rhino.UI.EtoExtensions.UseRhinoStyle(dlg)
    except Exception:
        pass
    _schrift_ueberall(dlg.Content)
    dlg.Closed += lambda s, ev: uhr.Stop()
    if not anzeigen:
        return dlg
    if rs_ki.schluessel(a()):
        testen()                                     # beim Oeffnen gleich zeigen, ob es geht
    dlg.ShowModal(Rhino.UI.RhinoEtoApp.MainWindow)


# ------------------------------------------------------------------------------------------------ Fenster
# Aufbau von oben nach unten, in der Reihenfolge der Arbeit: zeichnen - sagen - Vorschlaege bestaetigen.
# Alles Seltene liegt im Menue "⋯". Vorschlaege und Masse erscheinen erst, wenn es etwas zu entscheiden gibt.
def _ki_laeuft():
    try:
        l = (rotstift._zustand().get("ki") or {}).get("lauf")
        return bool(l and not l.get("fertig"))
    except Exception:
        return False


def _groesse():
    """Fensterhoehe an den sichtbaren Inhalt anpassen."""
    st = _st(); f = st.get("form"); lay = st.get("lay")
    if f is None or lay is None:
        return
    try:
        bedarf = lay.GetPreferredSize()
        neu = ed.Size(BREITE + 24, int(bedarf.Height) + 24)
        if f.ClientSize.Height != neu.Height or f.ClientSize.Width != neu.Width:
            f.ClientSize = neu
    except Exception:
        pass


def _anzeige():
    st = _st(); f = st.get("form")
    if f is None or not f.Visible:
        return
    doc = Rhino.RhinoDoc.ActiveDoc
    rs = rotstift._zustand()
    p = os.path.join(rotstift.ordner(doc), "vorschlaege.json")
    zeit = os.path.getmtime(p) if os.path.exists(p) else 0
    ki = _ki_laeuft()
    an = bool(rs.get("stift"))
    marke = (zeit, an, rs.get("farbe"), rotstift.stapel_offen(), rs.get("status"), ki, tuple(_gewaehlt()), tuple(rs.get("gewaehlt") or []))
    if marke == st.get("gesehen"):
        return
    ruhe = "Im Modell zeichnen – nach kurzer Pause erscheint die Vorschau" if an else "Bereit"
    try:
        st["status"].Text = rs.get("status") or ruhe      # die Meldung zuerst: sie muss auch erscheinen, wenn das Laden unten scheitert
    except Exception:
        pass
    farbe = rs.get("farbe") if rs.get("farbe") in rotstift.STIFTE else "rot"
    st["zeichnen"].Text = "  Stift weglegen (Esc)" if an else "  Zeichnen"
    st["zeichnen"].Image = _punkt(rotstift.STIFTE[farbe], 12)
    st["senden"].Text = "Abbrechen" if ki else "Senden"
    d = rotstift.laden(doc)
    offen = [v for v in d["liste"] if v["status"] == "offen"]
    lb = st["liste"]
    neu = [(v["id"], "%s   %s" % (v["id"], rotstift._kurz(rotstift._titel(v).replace("Notiz für KI: ", ""), 44))) for v in offen]
    if neu != st.get("zeilen"):
        st["zeilen"] = neu
        alt = None
        try:
            alt = lb.SelectedKey
        except Exception:
            pass
        lb.Items.Clear()
        for k, t in neu:
            it = ef.ListItem(); it.Text = t; it.Key = k
            lb.Items.Add(it)
        if alt and alt in [k for k, _t in neu]:
            lb.SelectedKey = alt
        # Rueckfrage: ist beim neuesten Vorschlag ein Mass nur angenommen, gleich markieren und die Masse zeigen
        if neu and not _gewaehlt() and offen[-1].get("mass_offen"):
            try:
                lb.SelectedKey = offen[-1]["id"]
            except Exception:
                pass
        lb.Height = min(max(len(neu), 1), 6) * 25 + 10
    # Im Modell ein Schild angeklickt: dieselbe Zeile hier markieren (nur wenn sich die Wahl im Modell geaendert hat)
    modell = list(rs.get("gewaehlt") or [])
    if modell != st.get("gew_modell"):
        st["gew_modell"] = modell
        if len(modell) == 1 and modell != _gewaehlt() and modell[0] in [k for k, _t in neu]:
            try:
                lb.SelectedKey = modell[0]
            except Exception:
                pass
    gew = _gewaehlt(); n = len(neu)
    st["teil_liste"].Visible = bool(neu)
    st["kopf_liste"].Text = ("VORSCHLÄGE  ·  %d" % n) if n else "VORSCHLÄGE"
    st["bauen"].Text = "Bauen" if (gew or n == 1) else "Alle bauen"
    st["verwerfen"].Text = "Verwerfen" if (gew or n == 1) else "Alle verwerfen"
    st["auswahl"].Text = ("%s markiert  ·  Markierung aufheben" % gew[0]) if gew else " "
    st["auswahl"].Visible = bool(gew)               # Link nur, wenn es etwas aufzuheben gibt
    st["hinweis"].Visible = not gew and n > 1       # bei einem einzigen Vorschlag gibt es nichts zu waehlen
    _mass_laden()
    _groesse()
    st["gesehen"] = marke                            # erst jetzt: scheitert etwas oben, wird beim naechsten Takt neu versucht


def _mass_laden():
    """Masse des markierten Vorschlags in den Editor holen. Ohne Masse bleibt der Abschnitt unsichtbar."""
    st = _st()
    ids = _gewaehlt()
    p = None
    if ids:
        try:
            p = rotstift.parameter(Rhino.RhinoDoc.ActiveDoc, ids[0])
        except Exception:
            p = None
    st["mass"] = p
    felder = (p or {}).get("felder", [])
    for i, (lab, box) in enumerate(st["mass_felder"]):
        da = i < len(felder)
        lab.Visible = da; box.Visible = da; box.Enabled = da
        if da:
            lab.Text = felder[i]["name"]
            box.Text = ("%.3f" % felder[i]["wert"]).rstrip("0").rstrip(".").replace(".", ",")
    vorg = (p or {}).get("vorgaben", [])
    for i, k in enumerate(st["mass_chips"]):
        da = i < len(vorg)
        k.Visible = da; k.Enabled = da
        if da:
            k.Text = vorg[i]["name"]
    st["mass_chipzeile"].Visible = bool(vorg)
    st["mass_merken"].Visible = bool(p and p.get("merkbar"))
    st["mass_merken"].Checked = bool(p and p.get("gemerkt"))
    st["teil_mass"].Visible = bool(felder)
    if p is not None:
        st["mass_kopf"].Text = ("MASSE IN METERN  ·  %s%s" % (p["name"], "  ·  bitte prüfen" if p.get("offen") else ("  ·  gemerkt" if p.get("gemerkt") else ""))).upper()


def _stapel(*teile):
    t = ef.TableLayout(); t.Spacing = ed.Size(0, 6)
    for x in teile:
        t.Rows.Add(ef.TableRow(ef.TableCell(x, True)))
    return t


def _mehr_menue(knopf):
    """Alles, was man selten braucht."""
    m = ef.ContextMenu()

    def punkt(text, tun):
        it = ef.ButtonMenuItem(); it.Text = text

        def klick(sender, e):
            try:
                tun()
            except Exception as ex:
                rotstift.status("Fehler: %s" % ex)
        it.Click += klick
        m.Items.Add(it)

    def anleitung():
        p = os.path.join(HIER, "ANLEITUNG.md")
        if hasattr(os, "startfile"):                 # Windows
            os.startfile(p)
        else:                                        # macOS: mit dem Standardprogramm oeffnen
            import subprocess
            if subprocess.call(["open", p]) != 0:
                subprocess.call(["open", "-e", p])   # kein Programm fuer .md: TextEdit

    def kopieren():
        doc = Rhino.RhinoDoc.ActiveDoc
        text = rotstift.aenderungen_text(doc)
        c = ef.Clipboard()
        c.Text = text
        n = text.count("\n  ")
        rotstift.status("Änderungsliste kopiert (%d Einträge) – in Mail oder Dokument einfügen" % n)

    punkt("Änderungen als Text kopieren", kopieren)
    m.Items.Add(ef.SeparatorMenuItem())
    punkt("Zuletzt Gebautes zurücknehmen", lambda: rotstift.aktion_einreihen("zurueck"))
    punkt("Alle Striche und Vorschläge löschen", lambda: rotstift.aktion_einreihen("loeschen"))
    m.Items.Add(ef.SeparatorMenuItem())
    punkt("KI einrichten …", ki_dialog)
    punkt("Wartenden Auftrag an die KI senden", lambda: rotstift.aktion_einreihen("ki"))
    punkt("IFC-Datei schreiben", lambda: rotstift.aktion_einreihen("ifc"))
    m.Items.Add(ef.SeparatorMenuItem())
    punkt("Anleitung öffnen", anleitung)
    punkt("Selbsttest", lambda: rotstift.aktion_einreihen("test"))
    try:
        m.Show(knopf)
    except Exception:
        m.Show()


def zeigen(doc=None):
    st = _st()
    if st.get("form") is not None:
        try:
            st["form"].Close()
        except Exception:
            pass
    if st.get("uhr") is not None:
        try:
            st["uhr"].Stop()
        except Exception:
            pass
    for alt in (st.get("leerlauf"), st.get("handler")):
        if alt is not None:
            try:
                Rhino.RhinoApp.Idle -= alt
            except Exception:
                pass
    st["handler"] = None

    f = ef.Form()
    f.Title = "Rotstift"
    f.Resizable = False
    f.Maximizable = False
    f.Minimizable = False
    f.Topmost = True
    f.ShowInTaskbar = False
    f.Padding = ed.Padding(12)
    try:
        f.Owner = Rhino.UI.RhinoEtoApp.MainWindow
    except Exception:
        pass
    zeichen = logo(64)
    try:
        zeichen.Save(os.path.join(HIER, "logo.png"), ed.ImageFormat.Png)
        f.Icon = ed.Icon(1.0, logo(32))
    except Exception:
        pass

    # --- Kopf: Logo, eine Zeile Zustand, Menue
    bild = ef.ImageView(); bild.Image = zeichen; bild.Size = ed.Size(30, 30)
    name = ef.Label(); name.Text = "Rotstift"
    _fest(name, _schrift(True, ed.SystemFonts.Default().Size + 4))
    status = _grau(ef.Label()); status.Text = "Bereit"; status.Width = BREITE - 80
    try:
        status.Wrap = ef.WrapMode.Word
    except Exception:
        pass
    titel = ef.TableLayout(); titel.Spacing = ed.Size(0, 0)
    titel.Rows.Add(ef.TableRow(ef.TableCell(name)))
    titel.Rows.Add(ef.TableRow(ef.TableCell(status)))
    mehr = ef.Button(); mehr.Text = "⋯"; mehr.Width = 34; mehr.ToolTip = "Mehr: zurücknehmen, löschen, KI einrichten, IFC, Anleitung"
    mehr.Click += lambda s, e: _mehr_menue(mehr)
    kopf = ef.TableLayout(); kopf.Spacing = ed.Size(8, 0)
    kopf.Rows.Add(ef.TableRow(ef.TableCell(bild), ef.TableCell(titel, True), ef.TableCell(mehr)))

    # --- 1  Zeichnen: ein grosser Knopf, daneben die Farben
    def stift_knopf():
        rs = rotstift._zustand()
        if rs.get("stift"):
            rotstift.aktion_einreihen("aus")
        else:
            _starte_stift(rs.get("farbe") if rs.get("farbe") in rotstift.STIFTE else "rot")
        _st()["gesehen"] = None
    zeichnen = _knopf("  Zeichnen", stift_knopf, _punkt(rotstift.STIFTE["rot"], 16),
                      "Stift nehmen und im Modell skizzieren: Linie = Wand, Rechteck auf Wand = Tür oder Fenster, Kritzel = weg, Kreis + Pfeil = verschieben. "
                      "Nach kurzer Pause erscheint die Vorschau.")
    zeichnen.Height = 38
    _fest(zeichnen, _schrift(True, ed.SystemFonts.Default().Size + 1))
    stiftzeile = ef.TableLayout(); stiftzeile.Spacing = ed.Size(4, 0)
    zl = ef.TableRow(); zl.Cells.Add(ef.TableCell(zeichnen, True))
    stifte = []
    for anzeige, farbe in STIFTE:
        tipp = ("Kurven-Stift: Schwarz wird nicht gedeutet, sondern zur sauberen Rhino-Kurve – Linie, Kreis, Linienzug oder "
                "Freiform, auf dem Modell oder dem Boden. Zum Weitermodellieren (Extrudieren, Loft …)." if farbe == "schwarz" else
                "%s zeichnen. Die Farben haben keine feste Bedeutung – sie helfen beim Dazusagen („blau sind Fenster“)." % anzeige)
        k = _knopf(" ", (lambda fa=farbe: (_starte_stift(fa), _st().__setitem__("gesehen", None))), _punkt(rotstift.STIFTE[farbe], 14), tipp)
        k.Width = 32; k.Height = 38
        stifte.append((k, farbe))
        zl.Cells.Add(ef.TableCell(k))
    stiftzeile.Rows.Add(zl)

    # --- 2  Sagen, was passieren soll
    feld = ef.TextArea(); feld.Height = 58; feld.Width = BREITE
    feld.ToolTip = "Ein Satz genügt, z. B. „Die Wand weg und hier eine Tür“. Enter schickt ab, Umschalt+Enter macht eine neue Zeile. Diktieren: Win+H."
    try:
        feld.Wrap = True
    except Exception:
        pass

    def schicken():
        if _ki_laeuft():
            rotstift.aktion_einreihen("ki_abbruch")
            return
        text = (feld.Text or "").strip()
        if not text:
            rotstift.status("Erst schreiben, was passieren soll (Diktieren: Win+H)")
            return
        rotstift.aktion_einreihen("senden", (text, _gewaehlt()))
        feld.Text = ""

    def taste(sender, e):
        try:
            if e.Key == ef.Keys.Enter and not e.Shift:
                e.Handled = True
                schicken()
        except Exception:
            pass
    feld.KeyDown += taste
    senden = _knopf("Senden", schicken, None, "Schickt den Satz zusammen mit der Skizze an die KI. Die Antwort kommt als Vorschau zurück – gebaut wird erst mit „Bauen“.")
    rueck = _knopf("Rückgängig", lambda: rotstift.aktion_einreihen("rueck"), None,
                   "Ein Schritt zurück: letzter Strich, letzte Deutung, letztes Verwerfen oder zuletzt Gebautes")

    # --- 3  Vorschlaege: erscheinen erst, wenn es welche gibt
    liste = ef.ListBox(); liste.Height = 50; liste.Width = BREITE

    def gewaehlt(sender, e):
        rotstift.aktion_einreihen("waehlen", _gewaehlt())
        _st()["gesehen"] = None
    liste.SelectedIndexChanged += gewaehlt
    liste.ToolTip = "Anklicken = nur diesen ändern · Doppelklick = Blick wie beim Zeichnen"

    def doppelklick(sender, e):
        ids = _gewaehlt()
        if ids:
            rotstift.aktion_einreihen("ansicht", ids[0])
    liste.MouseDoubleClick += doppelklick

    def abwaehlen(sender=None, e=None):
        try:
            liste.SelectedIndex = -1
        except Exception:
            pass
        rotstift.aktion_einreihen("waehlen", [])
        _st()["gesehen"] = None
    auswahl = ef.LinkButton(); auswahl.Text = " "; auswahl.Width = BREITE
    auswahl.Click += abwaehlen
    auswahl.Visible = False
    hinweis = _grau(ef.Label()); hinweis.Text = "Einen anklicken, um nur ihn zu ändern"; hinweis.Width = BREITE
    bauen = _knopf("Bauen", lambda: rotstift.aktion_einreihen("bauen", _gewaehlt()), None,
                   "Baut den markierten Vorschlag ins Modell – ohne Markierung alle")
    _fest(bauen, _schrift(True))
    anders = _knopf("Anders", lambda: rotstift.aktion_einreihen("anders", _gewaehlt()), None,
                    "Andere Deutung, z. B. Tür → Fenster → Abbruch (ohne Markierung: für den letzten)")
    verwerfen = _knopf("Verwerfen", lambda: rotstift.aktion_einreihen("verwerfen", _gewaehlt() or [v[0] for v in (_st().get("zeilen") or [])]), None,
                       "Entfernt den markierten Vorschlag – ohne Markierung alle. Im Modell geht auch: Vorschau durchstreichen.")
    kopf_liste = _kopf("Vorschläge")
    teil_liste = ef.Panel()
    teil_liste.Content = _stapel(kopf_liste, liste, hinweis, auswahl, _reihe(bauen, anders, verwerfen))
    teil_liste.Visible = False

    # --- 4  Masse: nur beim markierten Vorschlag mit Massen
    mass_kopf = _kopf("Maße in Metern")
    mass_felder = []
    mass_zeile = ef.TableLayout(); mass_zeile.Spacing = ed.Size(6, 2)
    kopfzeile = ef.TableRow(); wertzeile = ef.TableRow()
    for _i in range(3):
        lab = _grau(ef.Label()); lab.Text = " "
        box = ef.TextBox(); box.Enabled = False
        box.ToolTip = "Meter, z. B. 1,01 – Enter übernimmt"

        def mass_taste(sender, e):
            try:
                if e.Key == ef.Keys.Enter:
                    e.Handled = True
                    _mass_senden()
            except Exception:
                pass
        box.KeyDown += mass_taste
        mass_felder.append((lab, box))
        kopfzeile.Cells.Add(ef.TableCell(lab, True)); wertzeile.Cells.Add(ef.TableCell(box, True))
    mass_zeile.Rows.Add(kopfzeile); mass_zeile.Rows.Add(wertzeile)
    mass_chips = []
    for _i in range(3):
        def chip(i=_i):
            p = _st().get("mass")
            if p and i < len(p.get("vorgaben", [])):
                _mass_senden(dict(p["vorgaben"][i]["werte"]))
        k = _knopf(" ", chip, None, "Setzt diese Maße und übernimmt sie sofort")
        mass_chips.append(k)
    mass_chipzeile = _reihe(*mass_chips)
    mass_merken = ef.CheckBox(); mass_merken.Text = "für die nächsten merken"
    mass_merken.ToolTip = "An: alle weiteren Bauteile dieser Art bekommen diese Maße. Aus: das nächste richtet sich wieder nach dem Strich."
    mass_ok = _knopf("Übernehmen", lambda: _mass_senden(), None, "Die eingetragenen Maße auf die Vorschau anwenden")
    teil_mass = ef.Panel()
    merkzeile = ef.TableLayout(); merkzeile.Spacing = ed.Size(8, 0)
    merkzeile.Rows.Add(ef.TableRow(ef.TableCell(mass_merken, True), ef.TableCell(mass_ok)))   # Haken nimmt den Platz, Knopf so breit wie sein Text
    teil_mass.Content = _stapel(mass_kopf, mass_zeile, mass_chipzeile, merkzeile)
    teil_mass.Visible = False

    lay = ef.TableLayout()
    lay.Spacing = ed.Size(0, 8)
    lay.Width = BREITE
    for x in (kopf, stiftzeile, _kopf("Was soll passieren?"), feld, _reihe(senden, rueck), teil_liste, teil_mass):
        lay.Rows.Add(ef.TableRow(ef.TableCell(x, True)))
    f.Content = lay
    try:
        Rhino.UI.EtoExtensions.UseRhinoStyle(f)      # Farben und Schrift wie Rhino (hell/dunkel)
    except Exception:
        pass
    _schrift_ueberall(lay)                           # danach: Hausschrift, wo sie installiert ist

    st.update({"form": f, "lay": lay, "status": status, "liste": liste, "stifte": stifte, "zeichnen": zeichnen, "senden": senden,
               "teil_liste": teil_liste, "kopf_liste": kopf_liste, "hinweis": hinweis, "bauen": bauen, "verwerfen": verwerfen, "auswahl": auswahl,
               "teil_mass": teil_mass, "mass_kopf": mass_kopf, "mass_felder": mass_felder, "mass_chips": mass_chips,
               "mass_chipzeile": mass_chipzeile, "mass_merken": mass_merken, "mass_ok": mass_ok, "mass": None,
               "gesehen": None, "zeilen": None})
    h = System.EventHandler(_leerlauf)
    Rhino.RhinoApp.Idle += h
    st["leerlauf"] = h
    uhr = ef.UITimer(); uhr.Interval = 0.3
    uhr.Elapsed += _takt
    uhr.Start()
    st["uhr"] = uhr
    rotstift.ueberlagerung_an()
    try:
        rotstift.maus_an()
    except Exception as ex:
        Rhino.RhinoApp.WriteLine("[Rotstift] Schilder ohne Stift nicht anklickbar: %s" % ex)
    f.Show()
    _groesse()
    try:
        _anzeige()
    except Exception as ex:
        Rhino.RhinoApp.WriteLine("[Rotstift] Fenster: %s" % ex)
    return "Rotstift-Fenster geöffnet"


