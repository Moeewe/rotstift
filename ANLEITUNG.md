# Rotstift – im Modell skizzieren, das Modell ändert sich

Ein Stift, keine Befehle je Strichart. Was ein Strich bedeutet, ergibt sich aus seiner Form und aus dem,
was er im Modell trifft. Gebaut wird erst, wenn du zustimmst.

## Starten

1. Rhino mit dem Modell öffnen, **`RsPanel`** tippen – das Rotstift-Fenster erscheint.
   (Lief Rhino schon mit einer älteren Fassung: vorher Esc drücken; `RsPanel` lädt immer den aktuellen Stand.)
2. Ansicht einstellen (Grundriss oder Perspektive) und **Zeichnen** drücken. Der Stift ist an.
3. **Einfach zeichnen**, auch mehrere Striche hintereinander. Der Strich ist dick, liegt immer im Vordergrund und
   fängt nicht an Modellpunkten. Nach 1,5 s Pause erscheint die Vorschau; der Stift bleibt in der Hand.
4. Wenn die Striche allein nicht reichen: unter **Was soll passieren?** einen Satz schreiben, Enter.
5. Vorschläge prüfen – im Fenster oder direkt am Schild im Modell: **Bauen**, **Anders** (andere Deutung) oder **Verwerfen**.

Das Fenster zeigt nur, was gerade gebraucht wird: Die Vorschläge erscheinen, sobald es welche gibt, die Maße, sobald
ein Vorschlag mit Maßen markiert ist. Alles Seltene liegt im Menü **⋯** oben rechts (Gebautes zurücknehmen, alles
löschen, KI einrichten, IFC schreiben, Anleitung, Selbsttest).

Während der Stift an ist, kannst du die Ansicht wie gewohnt drehen und zoomen (rechte Maustaste, Mausrad).

## Der Stift

| Aktion | So geht es |
|---|---|
| Zeichnen | linke Maustaste oder Stift aufsetzen und ziehen |
| Sofort deuten, ohne die Pause abzuwarten | Enter |
| Offene Striche verwerfen | Esc |
| Stift weglegen | noch einmal Esc oder derselbe Knopf (heißt dann **Stift weglegen**) |
| Farbe wechseln | einen der vier Farbpunkte neben **Zeichnen** drücken (der Stift bleibt an) |
| Letzten Schritt zurück | **↶ Rückgängig** – nimmt der Reihe nach zurück: letzter Strich, letzte Deutung, letztes Verwerfen, letzter Wechsel, zuletzt Gebautes |
| Alles Offene weg | Menü **⋯** → **Alle Striche und Vorschläge löschen** (Rückgängig holt es zurück) |
| Eine Vorschau wegradieren | im Modell **durchstreichen** (Kritzel oder Kreuz über die Vorschau) |

Die Farben haben keine feste Bedeutung. Sie helfen, wenn du der KI etwas dazu sagst („blau sind Fenster, grün ist der Zaun“).

## Die Vorschau

Die Vorschau ist eine Überlagerung und kein Objekt im Modell: halbtransparente Flächen mit einem dunklen Schild.

| Farbe | Bedeutung | Kanten |
|---|---|---|
| Rot | neu (Wand, Raum) | durchgezogen |
| Gelb | Abbruch, Möbel weg | gestrichelt |
| Blau | Öffnung (Tür, Fenster) | durchgezogen |
| Grün | Zone, Laufweg, Verschieben | gestrichelt |
| Violett | Notiz oder Grasshopper-Hinweis für die KI | – |
| Schwarz | Kurve (schwarzer Stift), gebaut auf der Ebene `Rotstift::Kurven` | durchgezogen |

**Schild anklicken** (mit oder ohne Stift): Am Schild öffnet sich ein Menü mit **Bauen**, **Stattdessen: …** (jede andere
Deutung direkt), den **Maße**-Schnellantworten, **Frage an die KI daraus machen** und **Verwerfen**.

**Ganzen Raum verschieben:** Schleife um den Raum (mindestens zwei Wände liegen mit ihrer Mitte darin), dann gleich danach,
noch vor der Pause, ein Pfeil von innen nach außen. Ein Pfeil nach der Pause wird der Schleife nicht mehr zugeordnet. Wände, Glas, Möbel und alle weiteren Bauteile mit IFC-Klasse darin wandern gemeinsam (Adapter „direkt“).

Im Fenster steht jeder Vorschlag als Zeile. Zeile anklicken hebt ihn im Modell hervor; die Knöpfe gelten dann nur für ihn.
Ist nichts markiert, gelten **Bauen** und **Verwerfen** für alle. **Doppelklick** auf eine Zeile stellt die Kamera wieder so,
wie sie beim Zeichnen stand – praktisch, wenn man sich inzwischen weggedreht hat.

**Änderungen als Text kopieren** (Menü **⋯**): legt eine Liste aller Vorschläge in die Zwischenablage – gebaut, offen,
zurückgenommen, mit Kennung, Zeit und Maß. Zum Einfügen in Mail, Protokoll oder Abgabe.

**Wo die Skizzen bleiben:** Vorschläge und Notizen liegen in `rotstift_daten` neben der Modelldatei **und** im Modell selbst.
Gibst du nur die `.3dm` weiter, kommen sie beim Öffnen mit; es gilt jeweils der neuere Stand. (Speichern nicht vergessen.)
Eine offene Notiz hängt an den Bauteilen, die sie trifft. Wird eine solche Wand umgebaut (Tür geschnitten, gekappt …),
folgt die Notiz dem neuen Wandstück; nimmst du den Umbau zurück, hängt sie wieder am Original.

## Maße und Rückfragen

Jedes Schild nennt die Maße, die gebaut würden („Fenster 1,70 × 1,20 m · Brüstung 1,00“). Sind sie nur angenommen,
steht „Maße?“ dabei, und das Fenster markiert den Vorschlag von selbst:

- **Schnellantworten** setzen typische Werte mit einem Klick (Fenster: bodentief, Brüstung 0,60, Brüstung 1,00;
  Tür: 0,885 / 1,01 / 1,26; Wand: 11,5 / 15 / 24 cm).
- Oder Werte in Metern eintragen und **Übernehmen**.
- **für die nächsten merken**: an = alle weiteren Bauteile dieser Art bekommen diese Maße, ohne Nachfrage.
  Aus = das nächste richtet sich wieder nach dem Strich.

Gemerktes steht in `rotstift_daten\konfig.json` unter `merke` und gilt je Projekt.

## Woran Rotstift Bauteile erkennt

1. an der **IFC-Klasse** am Objekt (Attribut `IfcClass`: IfcWall, IfcWindow, IfcDoor, IfcCurtainWall, IfcFurniture …)
2. sonst am **Ebenennamen** (Wand, Glas, Fenster, Ausstattung, Möbel …; einstellbar unter `rollen` in `konfig.json`)
3. Objekte ohne solche Angaben an ihrer **Ähnlichkeit**: Gleicht ein Objekt deutlich den Wänden, Gläsern oder Möbeln,
   die Rotstift im selben Modell schon kennt, bekommt es deren Rolle. Rotstift lernt das je Projekt neu aus mindestens
   12 bekannten Bauteilen; im Zweifel bleibt das Objekt ohne Rolle. Abschalten: `"lernen_form": false` in `konfig.json`.
4. hat ein Modell gar keine Angaben, an der **Form**: schlank und raumhoch = Wand, klein und auf dem Boden = Möbel

## Was Rotstift lernt

- **Maße:** mit „für die nächsten merken“ (siehe oben).
- **Deutungen:** Stellst du dieselbe Deutung in derselben Lage zweimal um (z. B. Tür → Fenster), schlägt Rotstift beim
  nächsten Mal gleich die bevorzugte vor; das Schild trägt dann „gelernt“. Unverändert Gebautes zählt als Bestätigung.
- Beides gilt je Projekt (`rotstift_daten\konfig.json`, Schlüssel `merke` und `gelernt`).
  `rotstift.lernen_vergessen(doc)` setzt es zurück.

## Wände

Eine gezeichnete Wand wird nicht nachgezeichnet, sondern passend gemacht:

- rechtwinklig zur nächsten vorhandenen Wand (nicht zu einem Weltraster), Schräges bleibt schräg
- Anfang und Ende bündig an der Wandfläche; fehlt bis zu 90 cm, wird verlängert; über die Wand hinaus gezeichnet, wird gekürzt
- beginnt oder endet der Strich sichtbar auf einer Wand, wird genau dort angeschlossen
- Längen im 5-cm-Raster, Zittern an Ecken fällt weg
- Dicke und Höhe wie eingestellt bzw. gemerkt, sonst Höhe der Nachbarwand

Gebaute Bauteile tragen IFC-4-Angaben als Attribute (`IfcClass`, `PredefinedType`, `IfcName`, `Status` = NEW / EXISTING /
DEMOLISH, bei Tür und Fenster `OverallWidth` / `OverallHeight`).

## IFC-Dateien

Rhino 9 bringt kein IFC mit; Rotstift nutzt dafür die freie Bibliothek ifcopenshell (wird von Rhino einmalig nachgeladen).

- **IFC schreiben** (Knopf im Fenster oder `RsIfcExport`): alle sichtbaren Bauteile als IFC 4 neben das Modell
  (`<Modellname>.ifc`). Klasse, Name, Typ, Geschoss und Status kommen aus den Attributen; hat ein Objekt keine Klasse,
  gilt, was Rotstift erkennt (Wand, Glas, Möbel). Die Geometrie wird als Dreiecksnetz geschrieben, Farben bleiben.
  Übrige Attribute stehen im Eigenschaftssatz `Rotstift_Attribute`. Kurven, Schraffuren und Texte werden ausgelassen.
- **IFC lesen** (`RsIfcImport`): holt eine IFC-Datei auf die Ebenen `IFC::<Geschoss>::<Klasse>`. Jedes Bauteil bekommt
  seine IFC-Klasse als Attribut, Rotstift erkennt Wände, Fenster, Vorhangfassaden und Möbel dann ohne weitere Einstellung
  (Türen und andere Klassen sind noch keine Ziele für Striche; sie wandern nur beim Verschieben eines Raums mit).
- Grenzen: Wände werden als Netzkörper geschrieben, nicht als parametrische Wand mit Achse und Schichten; Öffnungen
  sind ausgeschnitten, aber nicht als `IfcOpeningElement` verknüpft; Räume (`IfcSpace`) fehlen noch.

Der Objektfang darf anbleiben; der Stift arbeitet in Bildpunkten und lässt sich davon nicht ablenken.

## Was erkannt wird

| Du zeichnest | Deutung | Wechsel mit **Anders** |
|---|---|---|
| Kritzel oder Kreuz auf einer Wand | Abbruch (ab 40 % der Länge: ganze Wand) | Teilabbruch, Tür, Fenster |
| Kritzel, Kreuz oder ein Strich quer über ein Möbel | Möbel weg | |
| Linie entlang einer Wand | Tür (bis 1,50 m) oder Fenster; in der Perspektive ab 50 cm Höhe Fenster | Abbruch |
| kurzer Strich quer durch eine Wand | Tür 1,01 m an der Stelle | Fenster |
| Linie oder Linienzug im freien Raum | neue Wand, begradigt, rechtwinklig, an Nachbarwände angeschlossen | Laufweg |
| Schleife im freien Raum | Zone (Rechteck am Raster) | Raum mit Wänden |
| Schleife um Möbel + Pfeil heraus | Gruppe verschieben | Möbel weg |
| Pfeil von einem Möbel weg | verschieben | |
| Pfeil durch eine Wand | Tür | |
| Pfeil auf einer Wand senkrecht nach oben (Perspektive) | Wand höher, bis zur Pfeilspitze (5-cm-Raster); das neue Stück ist rot | |
| Pfeil auf einer Wand senkrecht nach unten (Perspektive) | Wand niedriger, bis zur Pfeilspitze; das Abgeschnittene bleibt gelb als Abbruch | |
| alles mit dem **schwarzen** Stift | **Kurve**: keine Deutung, sondern eine saubere Rhino-Kurve (Linie, Kreis, Linienzug mit Ecken oder glatte Freiform) auf dem Modell oder dem Boden – zum Weitermodellieren | |
| Kritzel oder Kreuz über einer Vorschau | diese Vorschau verwerfen | |
| Handschrift, alles Unklare | Notiz mit Bildausschnitt für die KI | |
| irgendein Strich auf Grasshopper-Geometrie | Hinweis „GH: Komponente (Ausgang)“ samt Reglern für die KI | |

Liegt unter der Mitte eines Kreuzes ein Möbel, ist das Möbel gemeint, auch wenn die Striche die Wand dahinter streifen.

## Dazu sagen (KI)

Für alles, was die Regeln allein nicht deuten: Satz unter **Was soll passieren?** schreiben oder mit **Win+H**
diktieren, dann Enter oder **Senden** (Umschalt+Enter macht eine neue Zeile). Daraus wird ein Auftrag (A1, A2 …) mit
den Strichen, auf die er sich bezieht. Solange die KI arbeitet, heißt der Knopf **Abbrechen**.

**Eingebaute KI** (ohne Claude Code oder andere Zusatzprogramme):

1. Menü **⋯** → **KI einrichten …**: Anbieter wählen, Schlüssel einfügen, „Einverstanden“ ankreuzen, **Fertig**.
   Adresse und Modell sind hinterlegt. Der Schlüssel wird beim Einfügen gespeichert und sofort geprüft; unter
   *Prüfung* steht Schritt für Schritt, was geht (Verbindung, Schlüssel, gewähltes Modell, Probeauftrag).
   - Anbieter: Claude, OpenAI, Google Gemini, DeepSeek, Mistral, Grok (xAI), Qwen, OpenRouter, Ollama (lokal, ohne
     Schlüssel) oder eine eigene Adresse im OpenAI-Format. Der Link unter dem Anbieter führt zur Seite für den Schlüssel.
   - Das Modell wählt Rotstift aus dem, was der Schlüssel darf; unter *Erweitert* lässt es sich ändern.
   - *Claude* braucht einmalig ein Zusatzpaket: Knopf **Paket installieren** (Internet nötig, etwa eine Minute).
   - *DeepSeek* liest keine Bilder; es bekommt nur Satz und Bauteildaten.
2. Danach geht jeder Auftrag sofort im Hintergrund hinaus; Rhino bleibt bedienbar. In der Statuszeile steht „KI arbeitet …“,
   **Abbrechen** bricht ab (der Auftrag bleibt offen).
3. Die Antwort erscheint als normale Vorschau mit dem Zusatz „KI“. Gebaut wird erst mit **Bauen**; **↶ Rückgängig** nimmt
   alle Vorschläge einer Antwort auf einmal zurück.

Was die KI darf: Sie füllt nur ein festes Formular aus – Vorschlag lassen, umstellen oder verwerfen, neue Wand, Tür,
Fenster oder Abbruch in einer Wand, Möbel weg, verschieben, Zone, Maße setzen, Rückfrage, Notiz. Sie hat keinen Zugriff
auf Rhino und schreibt keinen Code. Rotstift prüft jeden Schritt (Kennungen, Koordinaten) und lehnt ab, was nicht passt.
Was der Katalog nicht kann (Zaun, Treppe, Material, Grasshopper), kommt als Notiz zurück.

Was hinausgeht: dein Satz, ein Bild der Ansicht mit den Strichen und Name, Lage und Maße der bis zu 80 Bauteile in
der Nähe. Der Schlüssel liegt geschützt bei dir: unter Windows verschlüsselt im Benutzerprofil (`%APPDATA%\Rotstift`), auf dem Mac im Schlüsselbund (Eintrag „Rotstift KI“). Nie neben dem Modell.

Ohne eingebaute KI geht es wie bisher: in Claude **„Rotstift“** sagen, dann bearbeitet der Assistent den Auftrag.

Modelle vergleichen: `rs_ki_pruef.py` schickt eingefrorene Aufträge (`pruefung\faelle`) an mehrere Modelle und bewertet die
Antworten. `rs_ki_pruef.fall_einfrieren(doc, "A1", "name", erwartet=[…])` legt einen echten Auftrag als Fall ab.

## Bauen

- **Leo-Campus-Modell** (`rotstift_daten\konfig.json`: `"adapter": "leo16"`): **Bauen** trägt die Änderung in
  `ausstattung\skizze_daten.json` ein (Kennung `RS-R<n>`) und baut die gewählte Variante neu (`SkA` / `SkB`, Standard B),
  rund 20 s. **Zurückbauen** oder **↶ Rückgängig** nimmt den Eintrag wieder heraus und baut erneut.
- **Andere Modelle** (`"adapter": "direkt"`, die Vorgabe): Wände werden im Dokument geschnitten, Neues liegt auf
  `Rotstift::Neu …`, Abgebrochenes bleibt gelb auf `Rotstift::Abbruch`. **↶ Rückgängig** und **Zurückbauen** nehmen
  Gebautes wieder aus dem Modell; der Vorschlag steht danach wieder als Vorschau da und lässt sich erneut bauen oder
  verwerfen. Das geht auch nach dem Speichern und Wiederöffnen, weil Rotstift die Originale geteilter Wände ausgeblendet
  auf `Rotstift::Ersetzt` aufhebt. Baut ein späterer Vorschlag auf einem früheren auf (Fenster in einer schon geteilten
  Wand), muss der spätere zuerst zurück. Rhinos Strg+Z nicht für Rotstift-Bauten benutzen: Rotstift merkt davon nichts.
- Voraussetzung: Das Modell ist in **Millimetern**. In Meter- oder Zentimeter-Modellen stimmen Erkennung und Maße nicht.
- Eine Zone mit dem Text „4 Hobelbänke“ stellt im Leo-Campus-Modell die Möbel dort auf.

## Rhino-Markup

Befehl **`RsMarkup`** öffnet Rhinos eigenes Markup (ab Rhino 9) mit Stift, Radierer und Text. Nach dem Speichern deutet
Rotstift die Striche; der Kommentar des Markups wird zum Auftrag an die KI. Die Ansicht zwischen Speichern und Deuten nicht drehen.
Achtung: Solange eine Markup-Sitzung offen ist (Ansicht „Gesperrt“, Haken und Kreuz unten rechts), sperrt Rhino alle
Skripte. Das Rotstift-Fenster reagiert dann nicht; erst Haken oder Kreuz drücken. Deshalb steht Markup nicht mehr als Knopf im Fenster.

## Wenn etwas nicht stimmt

- **Der Strich fängt an Punkten, Rückgängig oder die Knöpfe tun nichts:** Dann läuft nicht der Rotstift, sondern ein
  Rhino-Befehl (Sketch, Markup). Esc drücken bzw. die Markup-Sitzung schließen, dann `RsPanel` tippen und einen Farbknopf
  drücken. `RsPanel` repariert dabei auch Befehle aus älteren Fassungen.
- **Selbsttest** drücken: prüft in wenigen Sekunden 91 Punkte (88 ohne ifcopenshell); schickt nie etwas an eine KI an einer Probeszene abseits des Modells.
- Nicht gleichzeitig eine zweite Claude-Sitzung im selben Rhino bauen lassen; sie verstellt Kamera und aktuelle Ebene.
- Zum Ausprobieren ohne eigenes Modell: `rs_demo.szene(doc)` legt ein kleines Geschoss mit Wänden und Möbeln an.

## Befehle

`RsPanel` Fenster · `Rotstift` `RsBlau` `RsGruen` `RsOrange` Stift · `RsRueck` Rückgängig · `RsLeer` alles löschen ·
`RsOk` bauen · `RsAnders` andere Deutung · `RsNein` verwerfen · `RsZurueck` Gebautes zurücknehmen ·
`RsSag` Satz an die KI · `RsMarkup` Rhino-Markup · `RsIfcExport` `RsIfcImport` IFC · `RsTest` Selbsttest

## Einstellungen

`<Projektordner>\rotstift_daten\konfig.json` überschreibt die Vorgaben aus `rotstift.py` (`STANDARD`):
Wanddicke, Türmaße, Brüstung, Pause, welche Ebenen als Wand/Glas/Möbel gelten, Adapter.

## Aufbau (für die spätere Portierung)

`geste.py` Formerkennung (reines Python) · `rotstift.py` Blick, Deutung, Vorschau, Verlauf, KI-Schnittstelle ·
`rs_stift.py` der Stift · `rs_panel.py` das Fenster · `adapter_direkt.py`, `adapter_leo16.py` Bauen ·
`rs_test.py` Selbsttest · `rs_demo.py` Demo-Szene · `befehle\` eine Datei je Befehl (lädt geänderte Module selbst neu).
