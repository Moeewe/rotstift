# Rotstift – Protokoll für die KI (über Rhino-MCP `run_python`)

Der Mensch skizziert in Rhino. Regeln deuten das Eindeutige sofort. Alles mit `ki: true` und jeder
offene Auftrag (`RsSag`: Skizze + Satz) wartet auf dich. Du baust nie selbst: du legst Vorschauen hin,
der Mensch bestätigt mit `RsOk`.

## Einstieg

```python
import sys, json
P = r"<Pfad>\rotstift"
if P not in sys.path: sys.path.insert(0, P)
import rotstift
doc = __rhino_doc__
print(json.dumps(rotstift.lage(doc), ensure_ascii=False))
```

`lage` liefert:

- `auftraege`: `{id: "A1", text, vorschlaege: ["R3", …], bild}` – der Satz des Menschen und die Striche, auf die er sich bezieht.
- `offen`: alle offenen Vorschläge. Je Eintrag:
  - `art` (Regeldeutung): `wand_neu, raum, abbruch, abbruch_ganz, tuer, fenster, moebel_weg, verschieben, zone, weg, notiz`
  - `alternativen`, `ziele` (getroffene Bauteile mit `id`, `name`, `kennung`), `geo`.
    Wurde ein Ziel inzwischen umgebaut, zeigt `id` schon auf das neue Stück; `kette` nennt die früheren IDs, `gefolgt` den Vorschlag, der umgebaut hat.
  - `strich`: `farbe`, `form`, `trifft`, `punkte_3d` (mm, Modellkoordinaten) – die rohe Geste, unabhängig von der Regeldeutung
  - `bild` (ganze Ansicht mit Strichen), `schrift_bild` (Ausschnitt mit Handschrift), `text`

## Vorgehen

1. Bild(er) mit dem Read-Werkzeug ansehen, Handschrift lesen.
2. Den Satz auf die Striche verteilen. Farben und Reihenfolge im Satz helfen; `strich.trifft` sagt, welches Bauteil gemeint ist.
   Die Regeldeutung ist nur ein Hinweis – mit Text gilt der Text (grüner Linienzug + „Zaun“ ist keine Wand).
3. Je Strich eine der drei Möglichkeiten:
   - Deutung stimmt: nichts tun.
   - andere bekannte Art: `rotstift.anders(doc, ["R3"], art="fenster")`
   - neu fassen: `rotstift.setzen(doc, [{"art": …, "geo": …, "ziele": …, "text": …, "ersetzt": "R3"}])`
   - passt in keine Art (Zaun, Regal an die Wand drehen, Ebene einblenden): als `notiz` mit klarem `text` setzen und dem
     Menschen sagen, dass du das nach seinem Ja im Projekt selbst umsetzt (Daten/Skripte des Projekts).
4. Unklar? `rotstift.frage(doc, "R3", "Brüstung 1,00 m oder bodentief?")` hängt die Frage sichtbar an die Vorschau. Nicht raten.
5. `rotstift.erledigt(doc, "A1", "kurze Antwort")`, dann dem Menschen sagen: „Vorschau liegt, `RsOk` baut.“

## Wie die Vorschau funktioniert

Die Vorschau ist eine Überlagerung im Bild und liegt nicht als Objekt im Dokument. Maßgeblich ist allein
`rotstift_daten\vorschlaege.json` (mit Kopie im Modell, `doc.Strings` Abschnitt `Rotstift`); alles läuft über die Funktionen hier (`setzen`, `anders`, `verwerfen`, `frage`).
Nie selbst Vorschau-Geometrie ins Dokument legen. `rotstift.waehlen(doc, ["R7"])` hebt einen Vorschlag hervor.
Der Mensch kann eine Vorschau im Modell durchstreichen; sie ist dann verworfen.

## Maße

`rotstift.parameter(doc, "R7")` liefert die einstellbaren Maße (Meter), Schnellantworten und die IFC-Klasse;
`rotstift.parameter_setzen(doc, "R7", {"bruestung": 0.6, "hoehe": 1.6}, merken)` ändert sie
(`merken=True` gilt für alle weiteren dieser Art, `False` vergisst es, `None` lässt es, wie es ist).
`mass_offen: true` an einem Vorschlag heißt: die Maße sind nur angenommen. Nennt der Mensch Maße im Satz, setze sie;
nennt er keine, frage mit `rotstift.frage` nach statt zu raten.

## Woher die Striche kommen

- Der eigene Stift liefert Striche als Bildpunkte samt eingefrorenem Blick (Kamera beim Zeichnen). `strich.punkte_3d`
  sind die daraus getroffenen Modellpunkte; das Bild `bild` zeigt genau diesen Blick mit den Strichen.

- `quelle: "stift"` – Stiftknöpfe (Freihandkurve). `quelle: "markup:<Guid>"` – Rhinos eigenes Markup; dessen Kommentarfeld
  wird automatisch zum Auftrag. `rotstift.markup_lesen(doc)` wertet neue oder geänderte Markups sofort aus.
- `rotstift.zurueck(doc, ["R7"])` nimmt Gebautes zurück.
- `rotstift.selbsttest(doc)` prüft die Grundfunktionen an einer Probeszene; nach Änderungen am Plugin laufen lassen.

## Grasshopper (`art: "gh"`)

`ziele[i].gh.regler` listet bereits alle Regler stromaufwärts: `{regler (Guid), name, wert, min, max, weg}`;
`gh.meldungen` enthält Fehler und Warnungen der Komponente. Meist reicht das, um den richtigen Regler zu finden.


Trifft ein Strich sichtbare Grasshopper-Geometrie (GH1), entsteht kein Bauvorschlag, sondern ein Hinweis:
`ziele[i].gh = {komponente (InstanceGuid), name, nickname, ausgang, index, anzahl, dokument}` und `geo.ort` (Trefferpunkt, mm).
Damit weißt du, **welche Komponente** die bekritzelte Geometrie erzeugt, ohne das Bild deuten zu müssen.

1. Canvas lesen: Rhino-MCP `g1_get_canvas_graph`, die Komponente über ihre Guid finden, Eingänge stromaufwärts verfolgen.
2. Satz des Menschen (Auftrag) auf die Definition anwenden: Regler, Verbindungen oder Skriptkomponenten ändern
   (`g1_connect`, `g1_place_slider`, `g1_apply_graph` …), neu lösen (`g1_solve_graph`), Fehler lesen.
3. Vor größeren Umbauten der Definition im Chat sagen, was du ändern willst. Kleine, eindeutige Korrekturen
   (ein Reglerwert, eine falsche Verbindung) direkt ausführen und berichten.
4. `rotstift.erledigt(doc, "A1", …)` und den Hinweis mit `rotstift.verwerfen(doc, ["R3"])` wegnehmen.

Grenzen: nur GH1; nur Geometrie mit eingeschalteter Vorschau; Kurven und Punkte werden nicht getroffen;
liefern mehrere Komponenten dieselbe Geometrie, ist die genannte nicht zwingend die Ursache – stromaufwärts prüfen.

## Geometrie

- Grundriss in mm. `geo` je Art:
  - `wand_neu`, `raum`, `zone`, `weg`: `{"punkte": [[x, y], …]}` (Dicke/Höhe werden ergänzt)
  - `abbruch`, `abbruch_ganz`, `tuer`, `fenster`: von `rotstift.wandgeo_bei(doc, [x0, y0], [x1, y1])` holen (liefert `geo` und `ziele`
    der nächstliegenden Wand); für Fenster optional `geo["oz"] = [unterkante, oberkante]`.
  - `verschieben`: `{"vektor": [dx, dy]}` + `ziele`; `moebel_weg`: nur `ziele`
- `rotstift.annehmen(doc, ids)` und `rotstift.verwerfen(doc, ids)` nur, wenn der Mensch es im Chat ausdrücklich sagt.
