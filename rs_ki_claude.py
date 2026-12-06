# r: anthropic
# -*- coding: utf-8 -*-
"""Rotstift - KI-Anschluss Claude (Anthropic), ueber das offizielle Python-SDK.

Eine Anfrage, eine Antwort: Bild + Daten hinein, das ausgefuellte Formular (strukturierte Ausgabe) heraus.
Kein Werkzeugaufruf, keine Schleife. Laeuft im Hintergrundfaden und fasst Rhino nicht an.
"""
import json

MODELL = "claude-opus-5-5"            # Vorgabe; im Fenster "KI ..." aenderbar


ADRESSE = "https://api.anthropic.com"


def _client(e, key, zeit=None):
    import rs_ki
    rs_ki._paket_pfad()                   # Paket liegt in Rotstifts eigenem Ordner (rs_ki.claude_paket_installieren)
    import anthropic
    kw = {"timeout": float(zeit or e.get("zeit") or 180), "max_retries": 1}
    if key:
        kw["api_key"] = key
    # Adresse immer ausdruecklich setzen: sonst wuerde eine Umgebungsvariable ANTHROPIC_BASE_URL auf dem Rechner den
    # Schluessel des Nutzers stillschweigend an eine andere Adresse schicken.
    kw["base_url"] = e.get("basis_url") or ADRESSE
    return anthropic, anthropic.Anthropic(**kw)


def modelle(e, key):
    """IDs der Modelle, die der Schluessel benutzen darf (prueft zugleich den Schluessel)."""
    anthropic, client = _client(e, key, 20)
    try:
        return [m.id for m in client.models.list()]
    except anthropic.AuthenticationError:
        raise Exception("Schlüssel wurde abgelehnt – richtig kopiert? Ganz, ohne Leerzeichen?")
    except anthropic.PermissionDeniedError:
        raise Exception("der Schlüssel hat keine Berechtigung")
    except anthropic.APIConnectionError:
        raise Exception("keine Verbindung zu Anthropic – Internet?")


def fragen(paket, e, key, schema):
    anthropic, client = _client(e, key)
    kw = {"timeout": float(e.get("zeit") or 180)}

    inhalt = []
    if paket.get("bild_b64"):
        inhalt.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": paket["bild_b64"]}})
    inhalt.append({"type": "text", "text": paket["text"]})
    anfrage = dict(
        model=e.get("modell") or MODELL,
        max_tokens=16000,
        system=paket["system"],
        messages=[{"role": "user", "content": inhalt}],
        output_config={"effort": e.get("aufwand") or "high", "format": {"type": "json_schema", "schema": schema}},
    )
    try:
        if (e.get("basis_url") or ADRESSE).rstrip("/") != ADRESSE:
            antwort = client.messages.create(**anfrage)          # eigener Dienst: ohne Ersatzmodell
        else:
            # Lehnt das Modell aus Sicherheitsgruenden ab, laeuft die Anfrage serverseitig auf einem Ersatzmodell weiter
            antwort = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **anfrage)
    except anthropic.AuthenticationError:
        raise Exception("Schlüssel wurde abgelehnt (Knopf „KI …“ prüfen)")
    except anthropic.PermissionDeniedError:
        raise Exception("der Schlüssel darf dieses Modell nicht benutzen")
    except anthropic.NotFoundError:
        raise Exception("Modell „%s“ gibt es nicht" % anfrage["model"])
    except anthropic.RateLimitError:
        raise Exception("zu viele Anfragen oder Guthaben erschöpft – später noch einmal")
    except anthropic.BadRequestError as ex:
        raise Exception("Anfrage abgelehnt: %s" % getattr(ex, "message", ex))
    except anthropic.APIStatusError as ex:
        raise Exception("Fehler beim Anbieter (%s)" % ex.status_code)
    except anthropic.APITimeoutError:
        raise Exception("keine Antwort innerhalb von %d s" % int(kw["timeout"]))
    except anthropic.APIConnectionError:
        raise Exception("keine Verbindung zum Anbieter")

    if antwort.stop_reason == "refusal":
        raise Exception("das Modell hat die Anfrage abgelehnt")
    if antwort.stop_reason == "max_tokens":
        raise Exception("die Antwort wurde abgeschnitten")
    text = next((b.text for b in antwort.content if b.type == "text"), "")
    try:
        daten = json.loads(text)
    except Exception:
        raise Exception("die Antwort war kein gültiges Formular")
    u = antwort.usage
    return {"antwort": daten, "modell": antwort.model,
            "verbrauch": {"ein": getattr(u, "input_tokens", None), "aus": getattr(u, "output_tokens", None)}}
