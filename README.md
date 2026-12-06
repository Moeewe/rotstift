# Rotstift

Im Rhino-Modell skizzieren, wie mit dem Rotstift auf dem Plan – und das Modell ändert sich.
Eine Linie wird eine Wand, ein Strich durch die Wand eine Tür, ein Kreuz auf dem Möbel nimmt es weg.
Jede Deutung erscheint erst als Vorschau; gebaut wird nur, was du bestätigst, und alles lässt sich zurücknehmen.

*Sketch on top of a Rhino model like a red pen on a printed plan. Rules turn clear strokes (line → wall, slash
through a wall → door, cross → remove) into previews you confirm; everything else goes to an AI with the strokes
as 3D points plus a picture of the view. Rhino 9, Mac and Windows. Docs are in German.*

![Rotstift](logo.png)

## Was erkannt wird

| Du zeichnest | Rotstift schlägt vor |
|---|---|
| Linie im freien Raum | neue Wand (begradigt, rechtwinklig, angeschlossen) |
| kurzer Strich quer durch eine Wand | Tür |
| Linie entlang einer Wand | Tür oder Fenster |
| Kritzel oder Kreuz auf einer Wand | Abbruch |
| Pfeil von einem Möbel weg | verschieben |
| Kreuz über einem Möbel | Möbel weg |
| Pfeil auf einer Wand senkrecht nach oben / unten | Wand höher / niedriger, bis zur Pfeilspitze |
| alles mit dem schwarzen Stift | saubere Rhino-Kurve (Linie, Kreis, Freiform) zum Weitermodellieren |
| Handschrift, alles Unklare | Notiz – mit Bild und 3D-Strichen für die KI |

Die Farbe des Stifts zählt mit: Rot baut neu, Gelb reißt ab, Blau steht für Glas, Grün für Zonen, Schwarz für Kurven.

## Installieren (Rhino 9)

1. Diesen Ordner an einen festen Platz legen, z. B. `Dokumente/Rotstift`.
2. In Rhino `RunPythonScript` tippen und `Rotstift_installieren.py` wählen.
3. `RsPanel` öffnet das Rotstift-Fenster. **Zeichnen** drücken und ins Modell skizzieren.

`RsTest` prüft alles an einer eigenen Probeszene; das offene Modell bleibt unberührt.
Ausführlich: [ANLEITUNG.md](ANLEITUNG.md).

## Mit KI

Was die Regeln nicht eindeutig deuten (Handschrift, „hier ein Regal“, Fragen), kann an eine KI gehen:
Claude, OpenAI, Gemini, DeepSeek, Mistral, xAI, Qwen, OpenRouter, Ollama (lokal) oder eine eigene Adresse.
Den Schlüssel trägst du im Fenster ein; er liegt im Schlüsselbund (Mac) bzw. verschlüsselt im Benutzerkonto (Windows),
nie im Modell oder in diesem Ordner.

Die KI bekommt die Striche als 3D-Punkte mit den getroffenen Bauteilen und dazu ein Bild der Ansicht.
Ein Agent kann Rotstift auch über Rhino-MCP steuern: [AGENT.md](AGENT.md).

## Wo die Skizzen bleiben

Vorschläge, Notizen und Striche liegen in `rotstift_daten/vorschlaege.json` neben der `.3dm`-Datei.
Jeder Vorschlag hat eine Kennung (`R7`) und verweist auf die Bauteile, die er trifft (Objekt-ID), nicht nur auf einen Punkt.
Was gebaut wird, trägt die Kennung als Attribut im Modell; ersetzte Originale bleiben ausgeblendet im Modell erhalten
und wissen, durch welchen Vorschlag sie ersetzt wurden. So lässt sich jeder Schritt zurücknehmen und nachverfolgen.
**Änderungen als Text kopieren** (Menü ⋯) gibt die ganze Liste aus.

## Stand

- Getestet auf macOS mit Rhino 9 (Selbsttest `RsTest`).
- Windows ist vorbereitet, aber noch nicht auf einem echten Rechner geprüft.
- Die optionale Formerkennung braucht `numpy`, der IFC-Export `ifcopenshell`; ohne sie läuft der Rest normal.

Entwickelt von parametricsolutions für die Lehre.
