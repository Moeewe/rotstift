# -*- coding: utf-8 -*-
"""Rotstift - eingebaute KI: ein Auftrag (Striche + Satz) geht direkt aus Rhino an ein Sprachmodell,
die Antwort kommt als normale Vorschau zurueck. Kein Claude Code, kein MCP noetig.

Grundsatz: Das Modell bekommt keinen Zugriff auf Rhino und schreibt keinen Code. Es fuellt ein festes Formular
aus (SCHEMA): Schritte aus Rotstifts Katalog. Jeder Schritt wird hier geprueft (Kennungen, Koordinaten, Arten),
bevor daraus eine Vorschau wird. Gebaut wird weiterhin erst, wenn der Mensch "Bauen" drueckt.

Anschluesse:  rs_ki_claude.py  (Anthropic, offizielles SDK)   ·   rs_ki_openai.py  (OpenAI-Format, auch lokale Modelle)

Ablauf:  starten(doc, aid)  baut die Anfrage im Hauptfaden und schickt sie im Hintergrund ab
         abholen(doc)        (Takt von Stift oder Fenster) wendet eine fertige Antwort an
"""
import base64
import json
import math
import os
import sys
import threading
import time

import Rhino
import System

import rotstift

# Anbieter-Vorlagen: Adresse und Modellwahl sind hinterlegt, eingetragen wird nur der Schluessel.
# art "claude" = Anthropic-SDK, "openai" = OpenAI-Format (Chat Completions), das fast alle anderen Anbieter sprechen.
# modelle: bevorzugte Modell-IDs in dieser Reihenfolge; hinweise: Teilwoerter, falls keines davon angeboten wird
# (die Liste der Anbieter aendert sich staendig; gewaehlt wird aus dem, was der Schluessel wirklich darf).
VORLAGEN = {
    "claude": {"name": "Claude (Anthropic)", "art": "claude", "basis": "https://api.anthropic.com",
               "modelle": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-opus-5", "claude-sonnet-5"], "hinweise": ["opus", "sonnet"],
               "holen": "https://console.anthropic.com/settings/keys"},
    "openai": {"name": "OpenAI (ChatGPT)", "art": "openai", "basis": "https://api.openai.com/v1",
               "modelle": ["gpt-5-mini", "gpt-5", "gpt-4.1-mini", "gpt-4.1", "gpt-4o-mini", "gpt-4o"], "hinweise": ["gpt-5", "gpt-4.1", "gpt-4o"],
               "holen": "https://platform.openai.com/api-keys"},
    "gemini": {"name": "Google Gemini", "art": "openai", "basis": "https://generativelanguage.googleapis.com/v1beta/openai",
               "modelle": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"], "hinweise": ["flash", "pro"],
               "holen": "https://aistudio.google.com/apikey"},
    "deepseek": {"name": "DeepSeek", "art": "openai", "basis": "https://api.deepseek.com/v1", "bild": False,
                 "modelle": ["deepseek-chat", "deepseek-reasoner"], "hinweise": ["chat"],
                 "holen": "https://platform.deepseek.com/api_keys"},
    "mistral": {"name": "Mistral (Le Chat)", "art": "openai", "basis": "https://api.mistral.ai/v1",
                "modelle": ["mistral-medium-latest", "mistral-small-latest", "mistral-large-latest", "pixtral-large-latest"],
                "hinweise": ["medium", "small", "large"], "holen": "https://console.mistral.ai/api-keys"},
    "xai": {"name": "Grok (xAI)", "art": "openai", "basis": "https://api.x.ai/v1",
            "modelle": ["grok-4", "grok-4-fast", "grok-3-mini"], "hinweise": ["grok-4", "grok"], "holen": "https://console.x.ai"},
    "qwen": {"name": "Qwen (Alibaba)", "art": "openai", "basis": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
             "modelle": ["qwen-vl-max", "qwen-plus", "qwen-max"], "hinweise": ["qwen-vl", "qwen-plus", "qwen"],
             "holen": "https://modelstudio.console.alibabacloud.com/"},
    "openrouter": {"name": "OpenRouter (viele Modelle, ein Schlüssel)", "art": "openai", "basis": "https://openrouter.ai/api/v1",
                   "modelle": ["google/gemini-2.5-flash", "openai/gpt-5-mini", "anthropic/claude-sonnet-5-5"],
                   "hinweise": ["gemini-2.5-flash", "gpt-5-mini", "claude-sonnet"], "holen": "https://openrouter.ai/keys"},
    "ollama": {"name": "Ollama (lokal, ohne Schlüssel)", "art": "openai", "basis": "http://localhost:11434/v1", "ohne_schluessel": True,
               "modelle": [], "hinweise": ["qwen2.5vl", "qwen3-vl", "gemma3", "llama3.2-vision", "llava", "qwen", "llama"],
               "holen": "https://ollama.com/download"},
    "eigen": {"name": "Eigene Adresse (OpenAI-Format)", "art": "openai", "basis": "", "eigen": True, "ohne_schluessel": True,
              "modelle": [], "hinweise": [], "holen": ""},
}
ANBIETER = {k: v["name"] for k, v in VORLAGEN.items()}
VORGABE = {"anbieter": "claude", "modell": "", "basis_url": "", "einwilligung": False, "aufwand": "high", "automatisch": True,
           "zeit": 180, "modelle": {}}
AKTIONEN = ("lassen", "umstellen", "verwerfen", "wand", "oeffnung", "moebel_weg", "verschieben", "zone", "masse", "frage", "notiz")
ARTEN_OEFFNUNG = ("tuer", "fenster", "abbruch", "abbruch_ganz")

# Das Formular, das jedes Modell ausfuellt (JSON-Schema; alle Felder Pflicht, Unbenutztes leer)
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["antwort", "schritte"],
    "properties": {
        "antwort": {"type": "string", "description": "Ein bis zwei Sätze an den Menschen: was vorgeschlagen wird, was offen bleibt."},
        "schritte": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["aktion", "vorschlag", "art", "punkte", "ziele", "vektor", "text", "breite", "bruestung", "hoehe", "dicke"],
            "properties": {
                "aktion": {"type": "string", "enum": list(AKTIONEN)},
                "vorschlag": {"type": "string", "description": "Kennung eines offenen Vorschlags (z. B. R3), den der Schritt betrifft oder ersetzt; sonst leer."},
                "art": {"type": "string", "description": "bei umstellen: Zielart aus den Alternativen; bei oeffnung: tuer, fenster, abbruch oder abbruch_ganz; sonst leer."},
                "punkte": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                           "description": "Grundrisspunkte [x, y] in Millimetern (Modellkoordinaten). wand/zone: Linienzug; oeffnung: genau zwei Punkte auf der Wand."},
                "ziele": {"type": "array", "items": {"type": "string"}, "description": "Kennungen (id) von Bauteilen aus der Liste 'bauteile'."},
                "vektor": {"type": "array", "items": {"type": "number"}, "description": "bei verschieben: [dx, dy] in Millimetern; sonst leer."},
                "text": {"type": "string"},
                "breite": {"type": ["number", "null"], "description": "Meter"},
                "bruestung": {"type": ["number", "null"], "description": "Meter"},
                "hoehe": {"type": ["number", "null"], "description": "Meter"},
                "dicke": {"type": ["number", "null"], "description": "Meter"},
            }}},
    },
}

SYSTEM = """Du bist die Deutungshilfe im Rhino-Plugin Rotstift. Ein Architekt hat mit dem Stift auf sein 3D-Modell gezeichnet und einen Satz dazu gesagt. Deine Aufgabe: Satz und Striche zu konkreten Änderungsvorschlägen machen.

Du änderst nichts selbst. Du füllst das vorgegebene Formular aus; Rotstift zeigt deine Schritte als Vorschau, und der Architekt entscheidet mit „Bauen“.

Was du bekommst
- auftrag: der Satz des Architekten.
- vorschlaege: was Rotstifts Regeln aus den Strichen gedeutet haben (Kennung, Art, Alternativen, getroffene Bauteile, Geometrie, der rohe Strich mit Form, Farbe und 3D-Punkten). Die Regeldeutung ist nur ein Hinweis: Widerspricht ihr der Satz, gilt der Satz.
- bauteile: Wände, Glas und Möbel in der Nähe der Striche mit Kennung (id), Name, Rahmen und bei Wänden der Achse.
- das Bild der Ansicht mit den Strichen, wenn eines dabei ist.
- Koordinaten sind Modellkoordinaten in Millimetern, x/y ist der Grundriss, z zeigt nach oben. Maße im Formular (breite, bruestung, hoehe, dicke) sind Meter.

Die Schritte
- lassen: die Regeldeutung des Vorschlags stimmt.
- umstellen: der Vorschlag bekommt eine andere Art aus seinen Alternativen (art).
- verwerfen: der Vorschlag ist nicht gemeint.
- wand: neue Wand entlang punkte. Soll sie einen Vorschlag ersetzen, dessen Kennung in vorschlag.
- oeffnung: Tür, Fenster oder Abbruch in einer vorhandenen Wand; punkte = Anfang und Ende auf der Wand, art = tuer, fenster, abbruch oder abbruch_ganz.
- moebel_weg: die Möbel in ziele entfernen.
- verschieben: die Bauteile in ziele um vektor verschieben.
- zone: Fläche markieren (punkte, text als Bezeichnung).
- masse: Maße eines Vorschlags setzen, nur die genannten Felder, die anderen null.
- frage: eine Rückfrage an den Architekten, sichtbar am Vorschlag. Nimm sie, wenn etwas Wesentliches fehlt, statt zu raten.
- notiz: was der Katalog nicht kann (Zaun, Treppe, Material, Grasshopper …). Schreib in text genau, was gemeint ist.

Regeln
- Verwende nur Kennungen, die in vorschlaege oder bauteile stehen. Erfinde keine.
- Jeder Vorschlag des Auftrags bekommt genau eine Entscheidung (lassen, umstellen, verwerfen, ersetzt durch einen neuen Schritt, frage oder notiz).
- Neue Wände sollen an vorhandene Wände anschließen und rechtwinklig oder parallel zu ihnen laufen, wenn der Strich das nahelegt; nimm dafür die Wandachsen aus bauteile.
- Nennt der Satz Maße, setze sie. Nennt er keine und sind sie für das Ergebnis wichtig, frage nach.
- antwort: ein bis zwei schlichte Sätze auf Deutsch, was du vorschlägst und was offen ist."""


# ------------------------------------------------------------------------------------------------ Einstellungen und Schluessel
def _ordner():
    """Ablage fuer Einstellungen (und unter Windows den verschluesselten Schluessel): Windows %APPDATA%\\Rotstift,
    macOS ~/Library/Application Support/Rotstift."""
    if os.environ.get("APPDATA"):
        p = os.path.join(os.environ["APPDATA"], "Rotstift")
    elif sys.platform == "darwin":
        p = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Rotstift")
    else:
        p = os.path.join(os.path.expanduser("~"), "Rotstift")
    os.makedirs(p, exist_ok=True)
    return p


def einstellungen():
    e = dict(VORGABE)
    p = os.path.join(_ordner(), "ki.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                e.update(json.load(f))
        except Exception:
            pass
    if e.get("anbieter") == "openai" and e.get("basis_url") and "api.openai.com" not in e["basis_url"]:
        e["anbieter"] = "eigen"                      # aeltere Fassung: "OpenAI-Format" mit eigener Adresse
    if e.get("anbieter") not in VORLAGEN:
        e["anbieter"] = "claude"
    e["modelle"] = dict(e.get("modelle") or {})
    if e.get("modell") and not e["modelle"].get(e["anbieter"]):
        e["modelle"][e["anbieter"]] = e["modell"]     # frueher ein Feld fuer alle Anbieter
    return e


def einstellungen_schreiben(werte):
    e = einstellungen()
    e.update({k: v for k, v in werte.items() if k in VORGABE})
    e["modell"] = ""                                  # Modelle stehen je Anbieter in "modelle"
    with open(os.path.join(_ordner(), "ki.json"), "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=1)
    return e


def _dpapi():
    try:
        import clr
        clr.AddReference("System.Security.Cryptography.ProtectedData")
    except Exception:
        pass
    try:
        from System.Security.Cryptography import ProtectedData, DataProtectionScope
        return ProtectedData, DataProtectionScope
    except Exception:
        return None, None              # unter .NET 8 nicht immer geladen: Ersatzweg ueber PowerShell (gleiches Verfahren)


_PS_SCHUETZEN = "$s=[Console]::In.ReadToEnd().Trim(); ConvertTo-SecureString $s -AsPlainText -Force | ConvertFrom-SecureString"
_PS_LESEN = ("$h=[Console]::In.ReadToEnd().Trim(); $ss=ConvertTo-SecureString $h; "
             "[Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($ss))")


def _powershell(befehl, eingabe):
    """Windows-Datenschutz (DPAPI, angemeldeter Benutzer) ueber PowerShell; der Wert geht ueber stdin, nie als Argument."""
    import subprocess
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", befehl], input=eingabe.encode("utf-8"),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError("PowerShell: %s" % r.stderr.decode("utf-8", "replace").strip()[:200])
    return r.stdout.decode("utf-8").strip()


_MAC = sys.platform == "darwin"
_DIENST = "Rotstift KI"


def _mac_schluessel(anbieter, wert=None, loeschen=False):
    """Schluesselbund von macOS (security). Ohne wert: lesen."""
    import subprocess
    if loeschen:
        subprocess.call(["security", "delete-generic-password", "-s", _DIENST, "-a", anbieter],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return False
    if wert is not None:
        r = subprocess.call(["security", "add-generic-password", "-U", "-s", _DIENST, "-a", anbieter, "-w", wert],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r != 0:
            raise RuntimeError("Schlüsselbund hat den Schlüssel nicht angenommen (Fehler %d)" % r)
        return True
    try:
        out = subprocess.check_output(["security", "find-generic-password", "-s", _DIENST, "-a", anbieter, "-w"],
                                      stderr=subprocess.DEVNULL)
        return out.decode("utf-8").strip()
    except Exception:
        return ""


def schluessel_setzen(anbieter, wert):
    """Schluessel geschuetzt ablegen, nie neben dem Modell: unter Windows verschluesselt im Benutzerprofil
    (Windows-Datenschutz), unter macOS im Schluesselbund. Leerer Wert loescht ihn."""
    if _MAC:
        if not wert:
            return _mac_schluessel(anbieter, loeschen=True)
        return _mac_schluessel(anbieter, wert.strip())
    p = os.path.join(_ordner(), "schluessel_%s.dat" % anbieter)
    if not wert:
        if os.path.exists(p):
            os.remove(p)
        return False
    PD, Scope = _dpapi()
    if PD is not None:
        roh = System.Text.Encoding.UTF8.GetBytes(wert.strip())
        daten = bytes(bytearray(PD.Protect(roh, None, Scope.CurrentUser)))
    else:
        daten = b"ps:" + _powershell(_PS_SCHUETZEN, wert.strip()).encode("ascii")
    with open(p, "wb") as f:
        f.write(daten)
    return True


def schluessel(anbieter):
    """Der abgelegte Schluessel, sonst die uebliche Umgebungsvariable, sonst ''."""
    if _MAC:
        k = _mac_schluessel(anbieter)
        if k:
            return k
    p = os.path.join(_ordner(), "schluessel_%s.dat" % anbieter)
    if not _MAC and os.path.exists(p):
        try:
            with open(p, "rb") as f:
                roh = f.read()
            if roh.startswith(b"ps:"):
                return _powershell(_PS_LESEN, roh[3:].decode("ascii"))
            PD, Scope = _dpapi()
            if PD is None:
                return ""
            zu = System.Array[System.Byte](bytearray(roh))
            return System.Text.Encoding.UTF8.GetString(PD.Unprotect(zu, None, Scope.CurrentUser))
        except Exception:
            return ""
    return os.environ.get("ANTHROPIC_API_KEY" if anbieter == "claude" else "OPENAI_API_KEY", "")


def vorlage(e=None):
    e = e or einstellungen()
    return VORLAGEN.get(e["anbieter"], VORLAGEN["claude"])


def basis(e=None):
    """Adresse des eingestellten Anbieters: aus der Vorlage, nur bei "eigen" die eingetragene."""
    e = e or einstellungen()
    v = vorlage(e)
    return ((e.get("basis_url") or "") if v.get("eigen") else v["basis"]).rstrip("/")


def modell(e=None):
    """Gemerktes Modell fuer den Anbieter ('' = wird beim ersten Test oder Auftrag gewaehlt)."""
    e = e or einstellungen()
    return (e.get("modelle") or {}).get(e["anbieter"], "")


def bereit():
    """(ja/nein, Grund). Die KI laeuft nur mit Einwilligung und Schluessel (ausser lokal oder eigener Adresse)."""
    e = einstellungen()
    v = vorlage(e)
    if not e.get("einwilligung"):
        return False, "KI ist nicht eingerichtet (Menü ⋯ → KI einrichten)"
    if v.get("eigen") and not e.get("basis_url"):
        return False, "keine Adresse eingetragen (Menü ⋯ → KI einrichten)"
    if not v.get("ohne_schluessel") and not schluessel(e["anbieter"]):
        return False, "kein Schlüssel hinterlegt (Menü ⋯ → KI einrichten)"
    if v["art"] == "claude" and not claude_paket_da():
        return False, "das Claude-Paket fehlt noch (Menü ⋯ → KI einrichten → „Paket installieren“)"
    return True, ""


# ------------------------------------------------------------------------------------------------ Claude-Paket (einmalig)
def paket_ordner():
    """Eigener Ordner fuer Zusatzpakete (beruehrt Rhinos Python-Umgebung nicht), je Python-Version."""
    return os.path.join(_ordner(), "pakete-py%d%d" % sys.version_info[:2])


def _paket_pfad():
    p = paket_ordner()
    if os.path.isdir(p) and p not in sys.path:
        sys.path.append(p)


def claude_paket_da():
    _paket_pfad()
    try:
        import anthropic  # noqa: F401
        return True
    except Exception:
        return False


def _python():
    """Das Python, das Rhino mitbringt (sys.executable ist in Rhino das Programm selbst)."""
    for p in (os.path.join(sys.prefix, "python.exe"), os.path.join(sys.prefix, "python%d.%d" % sys.version_info[:2]),
              os.path.join(sys.prefix, "bin", "python3"), os.path.join(sys.prefix, "python3")):
        if os.path.isfile(p):
            return p
    raise RuntimeError("Rhinos Python nicht gefunden (%s)" % sys.prefix)


def claude_paket_installieren():
    """Das offizielle Anthropic-Paket in paket_ordner() laden (pip, braucht Internet). Blockiert; im Hintergrundfaden aufrufen."""
    import subprocess
    r = subprocess.run([_python(), "-m", "pip", "install", "--disable-pip-version-check", "--quiet", "--upgrade",
                        "--target", paket_ordner(), "anthropic"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError("Installation fehlgeschlagen: %s" % r.stderr.decode("utf-8", "replace").strip()[-300:])
    _paket_pfad()
    import importlib
    importlib.invalidate_caches()
    return claude_paket_da()


# ------------------------------------------------------------------------------------------------ Modelle und Verbindungstest
def _holen(url, kopf, zeit=20):
    import urllib.request
    req = urllib.request.Request(url, method="GET")
    for k, v in kopf.items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=zeit) as r:
        return json.loads(r.read().decode("utf-8"))


def modelle_holen(e, key):
    """Modell-IDs, die dieser Schluessel beim Anbieter benutzen darf. Prueft dabei Adresse und Schluessel."""
    v = vorlage(e)
    if v["art"] == "claude":
        import rs_ki_claude
        return rs_ki_claude.modelle(e, key)
    kopf = {"Authorization": "Bearer " + key} if key else {}
    daten = _holen(basis(e) + "/models", kopf)
    ids = [(m.get("id") or m.get("name") or "") for m in (daten.get("data") or daten.get("models") or [])]
    return [i[len("models/"):] if i.startswith("models/") else i for i in ids if i]


def modell_waehlen(anbieter, ids):
    """Bestes angebotenes Modell nach der Vorlage; sonst das erste."""
    v = VORLAGEN[anbieter]
    for m in v["modelle"]:
        if m in ids:
            return m
    fremd = ("embed", "audio", "tts", "whisper", "transcribe", "image", "dall-e", "moderation", "rerank", "realtime", "search")
    chat = [i for i in ids if not any(f in i.lower() for f in fremd)]
    for h in v["hinweise"]:
        treffer = sorted(i for i in chat if h in i.lower())
        if treffer:
            return treffer[0]
    return chat[0] if chat else ""


def modell_sichern(anbieter, m):
    e = einstellungen()
    e["modelle"][anbieter] = m
    einstellungen_schreiben({"modelle": e["modelle"]})


def _fehlertext(ex):
    """HTTP- und Netzfehler in einen Satz fuer Menschen."""
    import urllib.error
    if isinstance(ex, urllib.error.HTTPError):
        if ex.code in (401, 403):
            return "Schlüssel wurde abgelehnt – richtig kopiert? Ganz, ohne Leerzeichen?"
        if ex.code == 402:
            return "kein Guthaben beim Anbieter"
        if ex.code == 404:
            return "Adresse gibt es nicht (%s)" % ex.url
        if ex.code == 429:
            return "zu viele Anfragen oder Guthaben erschöpft"
        return "Fehler beim Anbieter (%s)" % ex.code
    if isinstance(ex, urllib.error.URLError):
        return "keine Verbindung (%s) – Internet? Bei Ollama: läuft das Programm?" % getattr(ex, "reason", ex)
    return "%s" % ex


def testen(e=None, key=None, melden=None):
    """Verbindungstest Schritt fuer Schritt. melden(zeile) bekommt jede Zeile sofort. Rueckgabe: (ok, zeilen).
    Laeuft im Hintergrundfaden; fasst Rhino nicht an. Kostet hoechstens eine sehr kleine Anfrage."""
    e = dict(e or einstellungen())
    v = vorlage(e)
    key = key if key is not None else schluessel(e["anbieter"])
    zeilen = []

    def z(ok, text):
        zeile = ("✓ " if ok else "✗ ") + text
        zeilen.append(zeile)
        if melden:
            melden(zeile)
        return ok
    if v.get("eigen") and not e.get("basis_url"):
        return z(False, "Adresse fehlt"), zeilen
    if not v.get("ohne_schluessel") and not key:
        return z(False, "Schlüssel fehlt – oben eintragen"), zeilen
    if not v.get("ohne_schluessel"):
        z(True, "Schlüssel gespeichert (%s)" % ("Schlüsselbund" if _MAC else "Windows-Profil, verschlüsselt"))
    if v["art"] == "claude" and not claude_paket_da():
        return z(False, "Claude-Paket fehlt – „Paket installieren“ drücken (einmalig, braucht Internet)"), zeilen
    t = time.time()
    try:
        ids = modelle_holen(e, key)
    except Exception as ex:
        return z(False, "Verbindung zu %s: %s" % (v["name"], _fehlertext(ex))), zeilen
    z(True, "Verbindung steht%s (%d Modelle, %.1f s)" % ("" if v.get("ohne_schluessel") else ", Schlüssel gültig", len(ids), time.time() - t))
    m = modell(e)
    if not m or (ids and m not in ids):
        m = modell_waehlen(e["anbieter"], ids)
        if not m:
            return z(False, "kein passendes Modell gefunden" + (" – in Ollama erst eines laden: ollama pull qwen2.5vl" if e["anbieter"] == "ollama" else "")), zeilen
        modell_sichern(e["anbieter"], m)
    e["modelle"] = dict(e.get("modelle") or {}); e["modelle"][e["anbieter"]] = m
    z(True, "Modell: %s" % m)
    t = time.time()
    try:
        erg = senden({"system": "Antworte mit dem Formular. Keine Schritte. antwort: genau das Wort OK.",
                      "text": "{\"auftrag\": \"Verbindungstest\"}", "bild": ""}, e, key)
        form = erg.get("antwort") or {}
        if not isinstance(form, dict) or "schritte" not in form:
            return z(False, "Antwort kam, aber nicht im Formular – dieses Modell eignet sich nicht"), zeilen
    except Exception as ex:
        return z(False, "Probeauftrag: %s" % ex), zeilen
    z(True, "Probeauftrag beantwortet (%.1f s)%s" % (time.time() - t, "" if v.get("bild", True) else " · liest keine Bilder, nur Daten"))
    return True, zeilen


# ------------------------------------------------------------------------------------------------ Anfrage bauen (Hauptfaden)
def _r(x):
    return int(round(x))


def _rahmen(bb):
    return [[_r(bb.Min.X), _r(bb.Min.Y), _r(bb.Min.Z)], [_r(bb.Max.X), _r(bb.Max.Y), _r(bb.Max.Z)]]


def _abstand(bb, p):
    dx = max(bb.Min.X - p[0], 0.0, p[0] - bb.Max.X); dy = max(bb.Min.Y - p[1], 0.0, p[1] - bb.Max.Y)
    return math.hypot(dx, dy)


def anfrage(doc, aid, umkreis=8000.0, hoechstens=80):
    """Alles, was das Modell braucht, als ein Paket: {"system", "text", "bild" (Pfad oder ''), "kennungen", ...}."""
    kfg = rotstift.konfig(doc)
    lage = rotstift.lage(doc)
    a = next((x for x in lage["auftraege"] if x["id"] == aid), None)
    if a is None:
        raise Exception("Auftrag %s ist nicht offen" % aid)
    vs = [v for v in lage["offen"] if v["id"] in a.get("vorschlaege", [])]
    punkte = []
    kurz = []
    for v in vs:
        s = v.get("strich") or {}
        p3 = s.get("punkte_3d") or []
        schritt = max(1, len(p3) // 24)
        duenn = [[_r(c) for c in p] for p in p3[::schritt]]
        punkte += [p[:2] for p in duenn]
        g = v.get("geo") or {}
        for key in ("punkte",):
            punkte += [p[:2] for p in g.get(key, [])]
        for key in ("p0", "p1"):
            if key in g:
                punkte.append(g[key][:2])
        kurz.append({"id": v["id"], "art": v["art"], "bezeichnung": rotstift._titel(v), "alternativen": [x for x in v.get("alternativen", []) if x != "notiz"],
                     "ziele": [{"id": z["id"], "name": z.get("name", ""), "rolle": z.get("rolle", "")} for z in v.get("ziele", [])[:30]],
                     "geo": {k: w for k, w in g.items() if k in ("punkte", "p0", "p1", "vektor", "dicke", "hoehe", "oz", "z0", "z1")},
                     "text": v.get("text", ""),
                     "strich": {"form": s.get("form", ""), "farbe": s.get("farbe", ""), "trifft": s.get("trifft", ""), "punkte_3d": duenn}})
    for v in vs:                                  # Ziele der Vorschlaege zaehlen auch als Naehe
        for z in v.get("ziele", []):
            o = None
            try:
                o = doc.Objects.FindId(System.Guid(z["id"]))
            except Exception:
                pass
            if o is not None:
                c = o.Geometry.GetBoundingBox(True).Center
                punkte.append([c.X, c.Y])
    kg = dict(kfg); kg["grasshopper"] = False
    alle = rotstift.ziele(doc, kg)
    nah = []
    for z in alle:
        d = min([_abstand(z["bb"], p) for p in punkte] or [0.0])
        if d <= umkreis:
            nah.append((d, z))
    nah.sort(key=lambda t: t[0])
    bauteile = []
    for d, z in nah[:hoechstens]:
        e = {"id": z["id"], "rolle": z["rolle"], "name": z["name"], "rahmen": _rahmen(z["bb"])}
        if z["rolle"] in ("wand", "glas"):
            try:
                ax = rotstift._achse(z)
                g = rotstift._wandgeo(z, ax["s0"], ax["s1"], ax)
                e["achse"] = [[_r(g["w0"][0]), _r(g["w0"][1])], [_r(g["w1"][0]), _r(g["w1"][1])]]
                e["dicke_mm"] = _r(g["dicke"])
            except Exception:
                pass
        bauteile.append(e)
    daten = {"auftrag": a["text"], "vorschlaege": kurz, "bauteile": bauteile,
             "vorgaben": {"wand_dicke_mm": kfg["wand_dicke"], "tuer_mm": kfg["tuer"], "fenster_mm": kfg["fenster"], "boden_z": kfg["boden_z"],
                          "gemerkt": kfg.get("merke", {})}}
    bild = a.get("bild") or ""
    if not (bild and os.path.exists(bild)):
        bild = ""
    return {"aid": aid, "system": SYSTEM, "text": json.dumps(daten, ensure_ascii=False), "bild": bild,
            "vorschlaege": [v["id"] for v in vs], "bauteil_ids": [z["id"] for z in alle], "daten": daten}


def bild_b64(pfad, hoechstens=1568):
    """PNG der Ansicht, auf hoechstens ~1568 Bildpunkte Kantenlaenge verkleinert, als Base64 (ohne Zeilenumbrueche)."""
    bmp = System.Drawing.Bitmap(pfad)
    try:
        f = min(1.0, float(hoechstens) / max(bmp.Width, bmp.Height))
        if f < 1.0:
            klein = System.Drawing.Bitmap(bmp, System.Drawing.Size(int(bmp.Width * f), int(bmp.Height * f)))
        else:
            klein = bmp
        ms = System.IO.MemoryStream()
        klein.Save(ms, System.Drawing.Imaging.ImageFormat.Png)
        roh = bytes(bytearray(ms.ToArray()))
        if klein is not bmp:
            klein.Dispose()
        return base64.standard_b64encode(roh).decode("ascii")
    finally:
        bmp.Dispose()


# ------------------------------------------------------------------------------------------------ Antwort pruefen und anwenden (Hauptfaden)
def _zahlen(liste, n):
    try:
        w = [float(x) for x in liste]
    except Exception:
        return None
    return w if len(w) >= n and all(math.isfinite(x) for x in w) else None


def pruefen(antwort, paket, grenzen=None):
    """Die Antwort des Modells gegen das Formular und gegen das Modell pruefen. Rueckgabe: (gueltige Schritte, Ablehnungen)."""
    gut, schlecht = [], []
    if not isinstance(antwort, dict) or not isinstance(antwort.get("schritte"), list):
        return [], ["Antwort hat nicht die erwartete Form"]
    vs = set(paket["vorschlaege"]); bt = set(paket["bauteil_ids"])
    alt = {v["id"]: v for v in paket["daten"]["vorschlaege"]}

    def im_modell(p):
        if grenzen is None:
            return True
        return grenzen[0] <= p[0] <= grenzen[2] and grenzen[1] <= p[1] <= grenzen[3]

    for i, s in enumerate(antwort["schritte"][:40]):
        if not isinstance(s, dict):
            schlecht.append("Schritt %d: kein Eintrag" % (i + 1)); continue
        ak = s.get("aktion"); rid = (s.get("vorschlag") or "").strip()
        grund = None
        if ak not in AKTIONEN:
            grund = "unbekannte Aktion %r" % ak
        elif rid and rid not in vs:
            grund = "Vorschlag %s gehört nicht zum Auftrag" % rid
        elif ak in ("lassen", "umstellen", "verwerfen", "masse", "frage") and not rid:
            grund = "%s ohne Vorschlag" % ak
        elif ak == "umstellen" and s.get("art") not in alt.get(rid, {}).get("alternativen", []):
            grund = "%s lässt sich nicht auf %r umstellen" % (rid, s.get("art"))
        elif ak in ("wand", "zone", "oeffnung"):
            pts = [_zahlen(p, 2) for p in (s.get("punkte") or [])]
            noetig = 3 if ak == "zone" else 2
            if any(p is None for p in pts) or len(pts) < noetig or (ak == "oeffnung" and len(pts) != 2):
                grund = "%s braucht %s gültige Punkte" % (ak, "genau 2" if ak == "oeffnung" else "mindestens %d" % noetig)
            elif not all(im_modell(p) for p in pts):
                grund = "%s liegt außerhalb des Modells" % ak
            elif ak == "oeffnung" and s.get("art") not in ARTEN_OEFFNUNG:
                grund = "oeffnung mit unbekannter Art %r" % s.get("art")
            elif sum(math.hypot(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]) for k in range(len(pts) - 1)) < 100:
                grund = "%s ist kürzer als 10 cm" % ak
            else:
                s = dict(s, punkte=[[round(p[0]), round(p[1])] for p in pts])
        elif ak in ("moebel_weg", "verschieben"):
            zl = [z for z in (s.get("ziele") or []) if z in bt]
            if not zl or len(zl) != len(s.get("ziele") or []):
                grund = "%s nennt unbekannte Bauteile" % ak
            elif ak == "verschieben":
                vk = _zahlen(s.get("vektor") or [], 2)
                if vk is None or math.hypot(vk[0], vk[1]) < 10 or math.hypot(vk[0], vk[1]) > 200000:
                    grund = "verschieben ohne brauchbaren Vektor"
                else:
                    s = dict(s, vektor=[round(vk[0]), round(vk[1])])
        elif ak in ("frage", "notiz") and not (s.get("text") or "").strip():
            grund = "%s ohne Text" % ak
        elif ak == "masse":
            w = {k: s.get(k) for k in ("breite", "bruestung", "hoehe", "dicke") if isinstance(s.get(k), (int, float))}
            if not w or any(not (0 <= x <= 30) for x in w.values()):
                grund = "masse ohne gültige Werte (Meter)"
        if grund:
            schlecht.append("Schritt %d: %s" % (i + 1, grund))
        else:
            gut.append(s)
    return gut, schlecht


def anwenden(doc, paket, antwort):
    """Gepruefte Schritte als Vorschau ablegen. Rueckgabe: Meldungszeilen."""
    aid = paket["aid"]
    bb = Rhino.Geometry.BoundingBox.Empty
    try:
        kg = dict(rotstift.konfig(doc)); kg["grasshopper"] = False
        for z in rotstift.ziele(doc, kg):
            bb.Union(z["bb"])
    except Exception:
        pass
    grenzen = (bb.Min.X - 50000, bb.Min.Y - 50000, bb.Max.X + 50000, bb.Max.Y + 50000) if bb.IsValid else None
    schritte, abgelehnt = pruefen(antwort, paket, grenzen)
    meld, neu = [], []
    namen = {}
    for b in paket["daten"]["bauteile"]:
        namen[b["id"]] = b
    for s in schritte:
        ak = s["aktion"]; rid = (s.get("vorschlag") or "").strip()
        try:
            if ak == "lassen":
                pass
            elif ak == "umstellen":
                rotstift.anders(doc, [rid], s["art"], lernen=False)
            elif ak == "verwerfen":
                rotstift.verwerfen(doc, [rid], _verlauf=False)
            elif ak == "frage":
                rotstift.frage(doc, rid, s["text"].strip()[:160])
                continue
            elif ak == "masse":
                rotstift.parameter_setzen(doc, rid, {k: s[k] for k in ("breite", "bruestung", "hoehe", "dicke") if isinstance(s.get(k), (int, float))}, None)
            else:
                e = {"text": (s.get("text") or "").strip()[:160], "sicher": 0.5}
                if rid:
                    e["ersetzt"] = rid
                if ak == "wand":
                    e.update({"art": "wand_neu", "geo": {"punkte": s["punkte"]}, "alternativen": ["weg"]})
                    if isinstance(s.get("dicke"), (int, float)) and 0.02 <= s["dicke"] <= 2:
                        e["geo"]["dicke"] = s["dicke"] * 1000.0
                    if isinstance(s.get("hoehe"), (int, float)) and 0.3 <= s["hoehe"] <= 30:
                        e["geo"]["hoehe"] = s["hoehe"] * 1000.0
                elif ak == "zone":
                    e.update({"art": "zone", "geo": {"punkte": s["punkte"]}, "alternativen": ["raum"]})
                elif ak == "oeffnung":
                    w = rotstift.wandgeo_bei(doc, s["punkte"][0], s["punkte"][1])
                    if w is None or w["abstand"] > 1500:
                        abgelehnt.append("%s: keine Wand an der Stelle" % s["art"]); continue
                    arten = [x for x in ("tuer", "fenster", "abbruch") if x != s["art"]]
                    e.update({"art": s["art"], "geo": w["geo"], "ziele": w["ziele"], "alternativen": arten})
                elif ak == "moebel_weg":
                    e.update({"art": "moebel_weg", "geo": {}, "ziele": [{"id": z, "name": namen.get(z, {}).get("name", ""), "rolle": namen.get(z, {}).get("rolle", "moebel"), "kennung": ""} for z in s["ziele"]]})
                elif ak == "verschieben":
                    e.update({"art": "verschieben", "geo": {"vektor": s["vektor"]},
                              "ziele": [{"id": z, "name": namen.get(z, {}).get("name", ""), "rolle": namen.get(z, {}).get("rolle", ""), "kennung": ""} for z in s["ziele"]]})
                elif ak == "notiz":
                    e.update({"art": "notiz", "geo": {}})
                ids = rotstift.setzen(doc, [e])
                neu += ids
                if ak in ("oeffnung", "wand") and any(isinstance(s.get(k), (int, float)) for k in ("breite", "bruestung", "hoehe")) and ak == "oeffnung":
                    rotstift.parameter_setzen(doc, ids[0], {k: s[k] for k in ("breite", "bruestung", "hoehe") if isinstance(s.get(k), (int, float))}, None)
        except Exception as ex:
            abgelehnt.append("%s: %s" % (ak, ex))
    text = (antwort.get("antwort") or "").strip()[:400] if isinstance(antwort, dict) else ""
    rotstift.erledigt(doc, aid, text)
    if neu:
        rotstift._merken("stapel", neu)              # Rueckgaengig nimmt die Vorschlaege der KI als einen Schritt zurueck
    if text:
        meld.append("KI: " + text)
    if neu:
        meld.append("KI-Vorschläge: " + ", ".join(neu))
    if abgelehnt:
        meld.append("Nicht übernommen (%d): %s" % (len(abgelehnt), "; ".join(abgelehnt[:4])))
    rotstift.status(("KI: " + text) if text else ("KI fertig: %d Vorschlag/Vorschläge" % len(neu)))
    doc.Views.Redraw()
    return meld


# ------------------------------------------------------------------------------------------------ Senden (Hintergrund) und Abholen (Takt)
def senden(paket, e=None, key=None):
    """Eine Anfrage an den eingestellten Anbieter. Blockiert; laeuft im Hintergrundfaden. Rueckgabe: {"antwort", "modell", "verbrauch"}.
    Hier wird kein Rhino angefasst."""
    e = dict(e or einstellungen())
    v = vorlage(e)
    key = key if key is not None else schluessel(e["anbieter"])
    if not v.get("bild", True):
        paket = dict(paket); paket["bild_b64"] = ""     # Modell liest keine Bilder: nur Daten schicken
    m = modell(e)
    if not m:                                          # noch nie getestet: Modell jetzt waehlen und merken
        m = modell_waehlen(e["anbieter"], modelle_holen(e, key))
        if m:
            modell_sichern(e["anbieter"], m)
    e["modell"] = m
    e["basis_url"] = basis(e)
    if v["art"] == "claude":
        import rs_ki_claude as an
    else:
        import rs_ki_openai as an
    return an.fragen(paket, e, key, SCHEMA)


def _zustand():
    return rotstift._zustand().setdefault("ki", {"lauf": None})


def laeuft():
    l = _zustand().get("lauf")
    return l["aid"] if l and not l.get("fertig") else None


def starten(doc, aid):
    """Auftrag im Hintergrund an die KI schicken. Rueckgabe: Meldungszeilen."""
    ok, grund = bereit()
    if not ok:
        return ["KI nicht gestartet: " + grund]
    if laeuft():
        return ["Die KI arbeitet noch an %s" % laeuft()]
    paket = anfrage(doc, aid)
    e = einstellungen(); key = schluessel(e["anbieter"])
    if paket["bild"]:
        paket["bild_b64"] = bild_b64(paket["bild"])
    lauf = {"aid": aid, "paket": paket, "start": time.time(), "fertig": False, "ergebnis": None, "fehler": None, "abbruch": False,
            "doc": doc.RuntimeSerialNumber}

    def arbeit():
        try:
            lauf["ergebnis"] = senden(paket, e, key)
        except Exception as ex:
            lauf["fehler"] = "%s" % ex
        lauf["fertig"] = True

    _zustand()["lauf"] = lauf
    t = threading.Thread(target=arbeit, name="Rotstift-KI")
    t.daemon = True
    t.start()
    rotstift.status("KI arbeitet an %s …" % aid)
    return ["Auftrag %s ist bei der KI (%s)" % (aid, ANBIETER.get(e["anbieter"], e["anbieter"]))]


def abbrechen():
    l = _zustand().get("lauf")
    if l and not l.get("angewendet"):
        l["abbruch"] = True
        _zustand()["lauf"] = None
        rotstift.status("KI abgebrochen – der Auftrag bleibt offen")
        return True
    return False


def abholen(doc):
    """Im Takt aufrufen (Hauptfaden): fertige Antwort anwenden, Wartezeit anzeigen. Rueckgabe: Meldungszeilen oder []."""
    l = _zustand().get("lauf")
    if not l:
        return []
    if not l["fertig"]:
        sek = int(time.time() - l["start"])
        if sek >= 3:
            rotstift.status("KI arbeitet an %s … %d s" % (l["aid"], sek))
        return []
    _zustand()["lauf"] = None
    if l.get("abbruch") or doc.RuntimeSerialNumber != l["doc"]:
        return []
    if l["fehler"]:
        rotstift.status("KI-Fehler: %s" % l["fehler"][:140])
        return ["KI-Fehler bei %s: %s" % (l["aid"], l["fehler"])]
    erg = l["ergebnis"]
    meld = anwenden(doc, l["paket"], erg["antwort"])
    v = erg.get("verbrauch") or {}
    if v:
        meld.append("Verbrauch: %s Eingabe / %s Ausgabe (%s, %d s)" % (v.get("ein", "?"), v.get("aus", "?"), erg.get("modell", ""), int(time.time() - l["start"])))
    return meld
