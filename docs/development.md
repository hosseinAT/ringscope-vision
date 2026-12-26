# Einrichtung, Tests und eigene Aufnahmen

## Docker

Die getestete Umgebung nutzt Linux x86-64, Python 3.12 und CPU-Inferenz. Unter Windows wird Docker Desktop mit Linux-Containern benötigt. Vor dem ersten Start mehrere Gigabyte freien Speicher und Netzverbindung für Python-Pakete und Modellgewichte vorsehen. Der Container erstellt seine Prüfdaten beim Build.

```bash
docker compose up --wait --build
python3 scripts/docker_check.py
docker compose stop
```

Die lokale Oberfläche ist über [127.0.0.1:8051](http://127.0.0.1:8051) erreichbar. Es gibt keine Benutzerverwaltung. Der Hostport ist an die Loopback-Adresse gebunden. Die Demo ist für synthetische Eingaben vorgesehen.

## Python ohne Container

Alle Befehle im Stammordner ausführen. `requirements.txt` legt die CPU-Variante von PyTorch fest. Die Entwicklungsabhängigkeiten umfassen zusätzlich Test- und Browserwerkzeuge. Der lokale Benutzer benötigt Schreibrechte für den Arbeitsordner `runtime`.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m ringscope prepare
python -m ringscope inspect data/scratch.png
python -m ringscope inspect runtime/media/line.mp4
python -m ringscope offline runtime/inspect.html
python -m ringscope serve --port 8051
```

Die erste Vorbereitung lädt die ViT-Gewichte, prüft die Integrität, generiert Gutbilder, trainiert den Autoencoder und erstellt den Patch-Speicher und die Demoaufnahmen. Die Schalter `RINGSCOPE_HOME` und `RINGSCOPE_THREADS` steuern Arbeitsordner und Anzahl der PyTorch-Threads. Der Standardwert ist drei CPU-Threads. Die Dienstversion kann PNG-, JPEG- und MP4-Dateien neu prüfen. Die selbstständige HTML-Datei enthält vorab berechnete Ergebnisse. Sie läuft auch offline und besitzt keine Upload-Funktion.

## HTTP-Vertrag

[OpenAPI](openapi.json) beschreibt die lokalen Endpunkte. Das Hochladen erfolgt als Binärinhalt. Der Server verwendet weder den ursprünglichen Dateinamen noch einen übergebenen Netzwerkpfad.

```bash
curl -fsS http://127.0.0.1:8051/healthz
curl -fsS -H 'Content-Type: application/octet-stream' \
  --data-binary @data/scratch.png http://127.0.0.1:8051/api/inspect > runtime/sample.json
curl -fsS http://127.0.0.1:8051/api/comparison
```

| Pfad | Inhalt |
| --- | --- |
| `GET /healthz` | Status, Gerät und Detektorkennung |
| `GET /api/demo/{key}` | Neuberechnung eines Beispiels mit `line`, `stress`, `glare` oder `image` |
| `GET /api/comparison` | Versionierte Messberichte beider Trainingsvarianten |
| `POST /api/inspect` | Hochgeladene Aufnahme mit Messwerten, Vorschaubildern und Ergebnis je Spur |

**Grenzen.** Maximal 25 MiB, ein Videostream, 1 bis 60 Bilder pro Sekunde, höchstens 360 Bilder bis 1920 × 1080 Pixel. Zulässige MP4-Codecs sind H.264, MPEG-4 und HEVC. Bilddateien sind auf 4.096.000 Pixel begrenzt. Die Aufnahme muss helle Ringe vor dunklem Hintergrund zeigen. Siehe [Prüfgeometrie](models.md). Ein leerer Bildausschnitt führt zu HTTP 422. Bei belegter Pipeline gibt der Dienst 429 zurück. Vorschaubilder werden bei Videos für jedes zweite Bild im Browser gespeichert. Für Verfolgung und Messung wird das komplette Video dekodiert.

`inspect` speichert CSV und JSON unter `runtime/results/<Modellkennung>`. In der CSV stehen der kombinierte Median, beide Modellwerte, die Anzahl der Messungen und der Prüfhinweis `batch_review`. Die Zeit bezieht sich auf das ausgewählte Beispielbild. Die JSON-Variante zeigt auch die Einzelwerte aller Messungen. Der CLI- und der Azure-Weg verzichten auf die eingebetteten Vorschaubilder.

## Qualitätssicherung

```bash
ruff check .
ruff format --check .
mypy ringscope
python -m ringscope openapi | diff -u docs/openapi.json -
python -m pytest -q --cov=ringscope --cov-report=term-missing
python -m playwright install --with-deps --only-shell chromium
python scripts/browser_check.py
```

Der Browsertest benötigt `runtime/inspect.html` aus dem vorherigen Abschnitt. Für den [Azure-Integrationstest](azure.md) wird zusätzlich Azurite benötigt. Die CI ruft den Test in einer temporären Umgebung auf. [Der Workflow](../.github/workflows/inspection.yml) führt auch einen Containerstart und die Bicep-Kompilierung aus.

## Messberichte neu berechnen

```bash
python -m ringscope evaluate
python -m ringscope prepare --base
python -m ringscope evaluate --base
python -m ringscope.robustness
```

Die Berichte werden nach `runtime/reports`, `runtime/reference` und `runtime/transfer` geschrieben. Die Test- und Trainingsdaten sind durch feste Seeds getrennt. Das Basisexperiment speichert sein eigenes Modell. Die Versionsdateien in `benchmarks` bleiben unverändert. Unterschiede zwischen CPU-Bibliotheken können kleine numerische Abweichungen erzeugen. Die UI zeigt die versionierten Ergebnisse und kennzeichnet die Offline-Ansicht als gespeicherten Prüflauf.

## Quellen und Nutzung

Der Code zur Vorverarbeitung, Merkmalsextraktion, Rekonstruktion, Verfolgung, Auswertung und Integration ist projektspezifisch. Der ViT nutzt separat heruntergeladene vortrainierte Gewichte. Deren [Modellkarte](https://huggingface.co/timm/vit_tiny_patch16_224.augreg_in21k_ft_in1k) nennt Apache-2.0. Maßgeblich sind die Bedingungen der jeweiligen Bibliotheken und Gewichte. Im Git-Repository befinden sich keine Modellgewichte, Kundenunterlagen, Zugangsdaten oder Aufnahmen aus einer realen Fertigung.
