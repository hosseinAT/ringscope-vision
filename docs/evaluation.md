# Messprotokoll und Grenzen

Die berichteten Werte stammen aus synthetischen Ringbildern und tatsächlich kodierten und wieder dekodierten MP4-Videos. Der Generator modelliert konzentrische Bearbeitungsspuren, Glanzzonen, verschiedene Durchmesser und Sensorrauschen. Es liegen keine Messdaten eines Kunden und keine unabhängigen Aufnahmen einer Produktionskamera vor.

## Versuchsaufbau

| Verwendung | Daten | Seeds |
| --- | --- | --- |
| Referenzmodell trainieren | 60 Gutbilder | 1000–1059 |
| Referenzmodell kalibrieren | 48 Gutbilder | 3000–3047 |
| Zusätzliche Gutbilder für das erweiterte Training | 60 Bilder mit variierter Belichtung, Unschärfe und Kompression | 5000–5059 |
| Zusätzliche Gutbilder für die Kalibrierung | 48 veränderte Bilder | 7000–7047 |
| Einzelbildtest unter Standardlicht | 48 Gutteile, 48 Fehlerteile | 51000–51095 |
| Einzelbildtest bei veränderter Aufnahme | 48 Gutteile, 48 Fehlerteile | 62000–62095 |
| Standardvideo und kurzes Störlicht | Je zwölf Teile mit fünf Fehlern | 84000 und 91000 als Start |
| Zusätzliche Videos nach Festlegung der Parameter | Je 16 Teile, davon acht mit Fehlern | 105000, 116000 und 127000 als Start |

Das erweiterte Modell nutzt die ersten beiden und die beiden zusätzlichen Gutteilserien. Aufgrund der größeren Referenzmenge wächst der Patch-Speicher von 384 auf 768 Einträge. Auch die Zahl der Optimierungsschritte steigt bei gleicher Epochenzahl. Ein Unterschied zwischen den Varianten lässt sich daher nicht allein der Datenaugmentation zuschreiben.

Der Test unter geänderten Aufnahmebedingungen motivierte die Erweiterung des Trainings. Seine zweite Auswertung ist ein Entwicklungsvergleich. Der [separate Videotest](../ringscope/robustness.py) verwendet neue Ringe und unveränderte Modellparameter. Die Warnlogik für ganze Prüfläufe wurde erst nach Sichtung dieser Grenzfälle ergänzt. Sie ändert keine Einzelvorhersagen.

## Einzelbilder

Als positiv zählt für den binären Vergleich ausschließlich ein Score ab 1,10. Ein Fehlerteil in der Nachprüfung gilt hier als nicht automatisch erkannt. Das operative Verfahren weist diese Teile gesondert aus. AUROC bewertet die Rangfolge unabhängig von der Entscheidungsgrenze. F1 ist der harmonische Mittelwert aus Präzision und Trefferquote der Fehlerklasse.

| Daten | Modell | Richtig aussortiert | Falsch aussortiert | F1 | AUROC |
| --- | --- | ---: | ---: | ---: | ---: |
| Standardlicht, erweitert | ViT mit PatchCore | 48/48 | 0/48 | 1,000 | 1,000 |
| Standardlicht, erweitert | Autoencoder | 36/48 | 0/48 | 0,857 | 0,860 |
| Standardlicht, erweitert | Kombination | 48/48 | 0/48 | 1,000 | 1,000 |
| Geänderte Aufnahme, Basis | ViT mit PatchCore | 48/48 | 48/48 | 0,667 | 1,000 |
| Geänderte Aufnahme, Basis | Autoencoder | 38/48 | 12/48 | 0,776 | 0,797 |
| Geänderte Aufnahme, Basis | Kombination | 48/48 | 25/48 | 0,793 | 0,981 |
| Geänderte Aufnahme, erweitert | ViT mit PatchCore | 48/48 | 0/48 | 1,000 | 1,000 |
| Geänderte Aufnahme, erweitert | Autoencoder | 36/48 | 0/48 | 0,857 | 0,892 |
| Geänderte Aufnahme, erweitert | Kombination | 46/48 | 0/48 | 0,979 | 1,000 |

**Einordnung.** Die feste Grenze des ursprünglichen PatchCore-Modells ist bei geänderter Aufnahme unbrauchbar, obwohl die Rangfolge die Klassen trennt. Der erweiterte PatchCore-Zweig allein erzielt in diesem Datensatz die besten Grenzwertentscheidungen. Die Kombination bleibt zur Gegenüberstellung beider Verfahren sichtbar. Die beiden feinen Kratzer 62079 und 62087 liegen mit etwa 1,00 im Nachprüfbereich.

Für die räumliche Bewertung wird der höchste Wert der Fehlerkarte mit der synthetischen Defektmaske verglichen. Eine Toleranz von drei Pixeln im normierten 128er-Ausschnitt ist zulässig. Die erweiterte Kombination trifft unter Standardlicht bei 48 von 48 Fällen, unter veränderter Aufnahme bei 46 von 48 Fällen. Der Test misst die Lage des Maximums und erlaubt keine Aussage zur Genauigkeit der Fehlerfläche.

## Videoanalyse

Die beiden Standardläufe enthalten je 181 Bilder bei 12 Bildern pro Sekunde, zwölf unterschiedliche Teile und 72 auszuwertende Ausschnitte. Pro Ring fallen sechs Messungen an. Der Abgleich der erkannten Teile mit dem bekannten Durchgangszeitpunkt erfolgt außerhalb des Detektors.

| Video | Auswertung | Richtig erkannte Fehler | Falsch aussortierte Gutteile |
| --- | --- | ---: | ---: |
| Standardlicht | Maximum | 5/5 | 0/7 |
| Standardlicht | Median | 5/5 | 0/7 |
| Kurze Reflexion | Maximum | 5/5 | 7/7 |
| Kurze Reflexion | Median | 5/5 | 0/7 |

Die Reflexion im zweiten Video ist absichtlich auf ein Bild pro Ring begrenzt. Der nächste Test verändert außerdem Vorschub, Belichtung, Kompression und Bewegungsunschärfe. Die Unterschiede zwischen diesen Szenarien lassen sich deshalb nicht allein mit der Geschwindigkeit erklären.

| Zusätzlicher Prüflauf | Bilder | Gutteile freigegeben | Gutteile zur Nachprüfung | Gutteile fälschlich aussortiert | Fehler aussortiert |
| --- | ---: | ---: | ---: | ---: | ---: |
| Langsam, 16 px je Bild | 305 | 0 | 8 | 0 | 8/8 |
| Schnell, 32 px je Bild | 154 | 0 | 4 | 4 | 8/8 |
| Anhaltende Reflexion | 192 | 0 | 0 | 8 | 8/8 |

Alle 48 erwarteten Durchgänge konnten zeitlich einer Spur zugeordnet werden. Die Klassifikation der Gutteile ist auf diesen zusätzlichen Aufnahmen unzureichend. Besonders problematisch sind Reflexionen, die mehrere Messungen desselben Rings überdecken.

Der Dienst markiert eine Charge zur manuellen Kontrolle, wenn eine Spur ohne Messung bleibt oder wenn bei mindestens acht gemessenen Bauteilen kein einziges als einwandfrei bewertet wurde. Die Warnung ist eine Heuristik. Eine vollständig fehlerhafte Charge und eine veränderte Beleuchtung können beide denselben Hinweis auslösen.

Vor einem Einsatz wären reale, freigegebene Referenzchargen pro Kamera und Beleuchtungsaufbau, eine unabhängige Prüfung nach Schicht und Fertigungslos sowie Kriterien für maximalen Falschausschuss und Fehlerschlupf nötig. Die Demo steuert keine Maschine.

[Messwerte der Basis](../benchmarks/base/summary.json) · [Erweitertes Training](../benchmarks/augmented/summary.json) · [Zusätzliche Videos](../benchmarks/transfer.json) · [Berechnung](../ringscope/evaluation.py)
