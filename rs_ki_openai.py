# -*- coding: utf-8 -*-
"""Rotstift - KI-Anschluss im OpenAI-Format (Chat Completions): OpenAI selbst, andere Anbieter mit diesem Format
und lokale Modelle (z. B. Ollama, LM Studio). Nicht fuer Claude gedacht; dafuer gibt es rs_ki_claude.py.

Braucht nur die Standardbibliothek. Laeuft im Hintergrundfaden und fasst Rhino nicht an.
Voraussetzung beim Modell: es liest Bilder und kann strukturiert (JSON) antworten.
"""
import json
import urllib.error
import urllib.request

BASIS = "https://api.openai.com/v1"


def _post(url, key, koerper, zeit):
    req = urllib.request.Request(url, data=json.dumps(koerper).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    with urllib.request.urlopen(req, timeout=zeit) as r:
        return json.loads(r.read().decode("utf-8"))


def fragen(paket, e, key, schema):
    basis = (e.get("basis_url") or BASIS).rstrip("/")
    zeit = float(e.get("zeit") or 180)
    inhalt = [{"type": "text", "text": paket["text"]}]
    if paket.get("bild_b64"):
        inhalt.append({"type": "image_url", "image_url": {"url": "data:image/png;base64," + paket["bild_b64"]}})
    koerper = {"model": e["modell"],
               "messages": [{"role": "system", "content": paket["system"]}, {"role": "user", "content": inhalt}],
               "response_format": {"type": "json_schema", "json_schema": {"name": "rotstift_schritte", "strict": True, "schema": schema}}}
    try:
        try:
            antwort = _post(basis + "/chat/completions", key, koerper, zeit)
        except urllib.error.HTTPError as ex:
            if ex.code not in (400, 422):
                raise
            if len(inhalt) > 1:                    # manches Modell liest keine Bilder: nur den Text schicken
                koerper["messages"][1]["content"] = paket["text"]
            # Aeltere oder lokale Modelle kennen das strenge Formular nicht: einfaches JSON verlangen, Formular in den Text
            koerper["response_format"] = {"type": "json_object"}
            koerper["messages"][0]["content"] = (paket["system"] + "\n\nAntworte ausschließlich mit einem JSON-Objekt nach diesem Schema:\n"
                                                 + json.dumps(schema, ensure_ascii=False))
            antwort = _post(basis + "/chat/completions", key, koerper, zeit)
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403):
            raise Exception("Schlüssel wurde abgelehnt – richtig kopiert? (Menü ⋯ → KI einrichten)")
        if ex.code == 404:
            raise Exception("Modell „%s“ oder Adresse gibt es nicht" % e["modell"])
        if ex.code == 402:
            raise Exception("kein Guthaben beim Anbieter")
        if ex.code == 429:
            raise Exception("zu viele Anfragen oder Guthaben erschöpft – später noch einmal")
        try:
            mehr = json.loads(ex.read().decode("utf-8")).get("error", {}).get("message", "")
        except Exception:
            mehr = ""
        raise Exception("Fehler beim Anbieter (%s) %s" % (ex.code, mehr[:160]))
    except urllib.error.URLError:
        raise Exception("keine Verbindung zu %s" % basis)
    except TimeoutError:
        raise Exception("keine Antwort innerhalb von %d s" % int(zeit))

    try:
        wahl = antwort["choices"][0]
        if wahl.get("finish_reason") == "length":
            raise Exception("die Antwort wurde abgeschnitten")
        if wahl["message"].get("refusal"):
            raise Exception("das Modell hat die Anfrage abgelehnt")
        text = wahl["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise Exception("unerwartete Antwort des Anbieters")
    text = text.strip()
    if text.startswith("```"):                       # manche Modelle packen das JSON in einen Codeblock
        text = text.strip("`")
        text = text[text.find("{"):]
    try:
        daten = json.loads(text)
    except Exception:
        raise Exception("die Antwort war kein gültiges Formular")
    u = antwort.get("usage") or {}
    return {"antwort": daten, "modell": antwort.get("model", e["modell"]),
            "verbrauch": {"ein": u.get("prompt_tokens"), "aus": u.get("completion_tokens")}}
