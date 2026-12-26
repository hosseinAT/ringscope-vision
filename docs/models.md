# Bildverarbeitung und Anomalieerkennung

## Prüfaufgabe

Gesucht werden Oberflächenabweichungen an einem einzelnen Ring in der Draufsicht. Kratzer, feine Haarrisse, punktförmige Vertiefungen und Flecken dienen zur Auswertung. Im Betrieb gibt das System eine Bewertung pro Ring und eine räumliche Fehlerkarte aus. Es trainiert keinen Klassifikator für die vier Defektarten. Die Kategorie steht ausschließlich im Testdatensatz.

## Bauteil finden und ausrichten

1. [Geometrie](../ringscope/geometry.py) konvertiert RGB in Grauwerte und trennt die hellen Metallflächen mit einer festen Grenze von 85 vom dunklen Band. Konturenhierarchie und das größte eingeschlossene Loch beschreiben Außenkante und Bohrung.
2. Der Radius muss mindestens 30 Pixel betragen. Das Verhältnis von Innen- zu Außenradius muss zwischen 0,40 und 0,61 liegen. Die Mittelpunkte dürfen höchstens um zehn Prozent des Außenradius voneinander abweichen. Randanschnitte, massive Scheiben und stark exzentrische Löcher werden verworfen.
3. Eine affine Transformation verschiebt den Mittelpunkt in die Mitte eines 128 × 128 Pixel großen Ausschnitts und skaliert den Außenradius auf 54 Pixel. Bei der Auswertung werden Masken mit Nearest-Neighbor-Interpolation transformiert.
4. Eine Ringmaske zwischen 57 und 90,5 Prozent des Außenradius begrenzt die Bewertung. Fasen, Bohrung und Hintergrund sind ausgenommen. Ein Fehler ausschließlich auf der ausgeschlossenen Kante kann deshalb übersehen werden.

Die Messung setzt einen kalibrierten Bildaufbau voraus. Vor der Übernahme auf einen anderen Prüfplatz müssen Geometrie, Beleuchtung und der gültige Messbereich überprüft werden.

## Vision Transformer

[vit.py](../ringscope/models/vit.py) implementiert den verwendeten Teil eines ViT-Tiny mit PyTorch-Operationen. Die Eingabe wird auf 224 × 224 Pixel interpoliert und als normiertes Dreikanalbild bereitgestellt. Ein Faltungskern mit 16 Pixeln Kantenlänge und Schrittweite 16 erzeugt 196 Tokens. Ein Klassen-Token und Positionsvektoren ergänzen die Sequenz.

Jeder der sieben ausgeführten Blöcke berechnet vor der Attention eine Layer-Normalisierung. Drei Attention-Köpfe arbeiten mit jeweils 64 Merkmalen. Der Residualpfad wird nach der Attention und nach dem MLP mit GELU wieder addiert. Die letzten fünf Blöcke und der Klassifikationskopf werden für diese Aufgabe nicht benötigt.

In den Blöcken 3 und 7 werden 192 Merkmale pro Position entnommen. Ein 3 × 3-Mittelwertfilter ergänzt den lokalen Kontext mit halbem Gewicht. Der zusammengesetzte, L2-normalisierte Deskriptor hat 768 Dimensionen. 56 der 196 Positionen liegen mit ihrem Zentrum in der Ringmaske.

Die Gewichte stammen aus dem veröffentlichten [ViT-Tiny-Checkpoint](https://huggingface.co/timm/vit_tiny_patch16_224.augreg_in21k_ft_in1k). Die Downloadfunktion prüft die feste Revision und SHA-256-Prüfsumme. Die Parameter des Transformers bleiben eingefroren. Für dieses Projekt werden der Patch-Speicher aufgebaut und der Autoencoder trainiert. Der Modellabruf erfolgt beim Vorbereiten der Umgebung. Die Bildinferenz benötigt keinen externen KI-Dienst.

## PatchCore-Variante mit ViT-Merkmalen

Die [Implementierung](../ringscope/models/patchcore.py) folgt dem Grundprinzip von [PatchCore](https://arxiv.org/abs/2106.08265) mit einem eingefrorenen ViT als Merkmalsextraktor und einer definierten Ringmaske.

- Aus 120 fehlerfreien Ringbildern entstehen 6.720 gültige Deskriptoren. Eine Zufallsprojektion auf 64 Dimensionen mit festem Seed beschleunigt die Auswahl.
- Der Startpunkt hat den größten Abstand zum Schwerpunkt. Anschließend wird jeweils der Punkt mit dem größten Abstand zu seiner nächsten bereits ausgewählten Referenz hinzugefügt. Die 768 gespeicherten Referenzen enthalten weiterhin alle ursprünglichen Merkmale.
- Für jede gültige Position wird die kleinste euklidische Distanz zur Referenzmenge berechnet. Die Position mit der größten solchen Distanz liefert den ungewichteten Bildwert.
- Für die nächstgelegene Referenz bestimmt der Algorithmus neun Nachbarn einschließlich der Referenz. Mit den Abständen `dᵢ` der auffälligsten Prüfposition zu diesen Nachbarn und dem besten Abstand `d*` entsteht das Gewicht `1 − exp(d* − logsumexp(dᵢ))`. Das Produkt aus Gewicht und `d*` ergibt den PatchCore-Wert.
- Die Ortskarte wird aus den lokalen Distanzen interpoliert. Die Ringmaske wird erneut angewendet.

## Faltungsautoencoder

Der [Autoencoder](../ringscope/models/autoencoder.py) reduziert den normierten Grauwertausschnitt über vier Faltungsschichten auf eine Repräsentation mit 8 × 8 × 8 Werten. Vier transponierte Faltungen rekonstruieren die Oberfläche. Im Training wird die Eingabe leicht verrauscht. Ziel ist das unverrauschte Gutbild. Der gewichtete quadratische Fehler gibt den Pixeln des Prüfrings das vierfache Gewicht.

Optimiert wird mit AdamW, Lernrate 0,004, Batchgröße 12 und 26 Epochen. Die [Verlustkurve](../benchmarks/augmented/training.json) ist gespeichert. Zur Inferenz wird der absolute Rekonstruktionsfehler mit einem 5 × 5-Mittelwertfilter geglättet. Der Mittelwert der 20 größten gültigen Kartenwerte liefert den zweiten Bildwert.

## Kalibrierung und Entscheidung

Für jede Methode wird der Bildwert durch das 97,5-Prozent-Quantil auf einer separaten Gutteilserie geteilt. Mit `P` für PatchCore und `A` für den Autoencoder ist der kombinierte Wert `0,55 × P + 0,45 × A`. Die Fehlerkarte zieht zusätzlich den mittleren örtlichen Hintergrund der Kalibrierungsbilder ab. Sie dient der visuellen Fehlersuche. Die Höhe der Karte ist keine Wahrscheinlichkeit und keine Tiefenmessung.

| Kombinierter Wert | Handlung im Demonstrator |
| --- | --- |
| Unter 0,95 | In Ordnung |
| 0,95 bis unter 1,10 | Nachprüfung |
| Ab 1,10 | Auffällig, im Dashboard als Ausschuss markiert |
| Weniger als drei Videomessungen | Immer Nachprüfung |

Die Entscheidung wird auf ungerundeten Werten getroffen. Eine Anzeige mit zwei Nachkommastellen kann nahe der Grenze gerundet erscheinen. Der Median der kombinierten Messwerte lässt sich nicht allgemein aus den beiden separat angezeigten Modellmedianen errechnen.

## Zeitliche Zuordnung

[tracking.py](../ringscope/tracking.py) prognostiziert die horizontale Position mit einem geglätteten Geschwindigkeitswert. Eine lineare Zuordnung minimiert die Summe aus normierter Positions- und Radiusabweichung über alle Kandidaten eines Bildes. Die Zuordnung verwirft starke Rückwärtsbewegung, große Größensprünge und Lücken von mehr als zwei fehlenden Bildern.

Die [Pipeline](../ringscope/pipeline.py) wertet je Spur höchstens neun Ausschnitte im mittleren Messfenster von 15 Prozent der Bildbreite aus. Für den Bericht zählt der Median der fusionierten Einzelwerte. Die Fehlerkarte stammt aus der Messung mit dem kleinsten Abstand zu diesem Median. Eine Spur ohne gültige Messung wird als `unmeasured_tracks` gezählt. Wenn keine einzige Messung vorliegt, signalisiert der Dienst einen Fehler. Die Ringnummern gelten nur innerhalb einer Aufnahme.
