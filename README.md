# RingScope Vision

[![Inspection and Azure contract](https://github.com/hosseinAT/ringscope-vision/actions/workflows/inspection.yml/badge.svg?branch=main)](https://github.com/hosseinAT/ringscope-vision/actions/workflows/inspection.yml)

**Bild- und Videoanalyse für die optische Qualitätsprüfung am Förderband.** Eine Kamera erfasst einen Metallring mehrmals. Welche Auffälligkeit ist ein Oberflächenfehler und welche nur eine kurze Reflexion? RingScope verfolgt die Ringe über mehrere Bilder, lokalisiert Abweichungen und erzeugt eine Entscheidung pro Bauteil.

*Industrial computer vision for image and video inspection. A frozen Vision Transformer, PatchCore and a convolutional autoencoder score surface anomalies. Temporal tracking combines multiple observations into one result per part. An Azure batch worker uses object storage and queues.*

[Start](#in-wenigen-schritten-zur-demo) · [Bildverarbeitung und Modelle](docs/models.md) · [Messprotokoll](docs/evaluation.md) · [Azure](docs/azure.md) · [Entwicklung](docs/development.md) · [OpenAPI](docs/openapi.json)

![RingScope zeigt den zweiten Ring mit Kratzer, Fehlerkarte, Modellwerten und zwölf Prüfentscheidungen](docs/overview.png)

## In wenigen Schritten zur Demo

**Ohne Installation.** Im letzten erfolgreichen [GitHub-Testlauf](https://github.com/hosseinAT/ringscope-vision/actions/workflows/inspection.yml) das Artefakt `synthetic-inspection` herunterladen, entpacken und `inspect.html` im Browser öffnen. Die HTML-Datei enthält die aufgezeichneten Ergebnisse und benötigt keine Netzwerkverbindung.

**Mit eigener Inferenz.** Für Linux x86-64 mit Docker Compose v2 oder Docker Desktop unter Windows mit Linux-Containern. Der erste Build benötigt Internetzugang, CPU-Zeit für das Training und mehrere Gigabyte freien Speicher.

```bash
docker compose up --wait --build
```

Unter Windows startet alternativ `Start-Demo.cmd` die Anwendung. [Lokale Prüfansicht öffnen](http://127.0.0.1:8051). Zum Beenden im Projektordner `docker compose stop` ausführen.

1. Im Standardvideo **R-02** auswählen. Der Kratzer ist links am Ring zu sehen. Die warme Zone der Fehlerkarte zeigt seine Lage.
2. **Video · Störlicht** wählen. Der Median der sechs Aufnahmen pro Bauteil unterdrückt eine kurze Reflexion.
3. **Video · Dauerreflexion** auswählen. Hier stößt das Verfahren an eine Grenze. Eine Warnung fordert zur manuellen Kontrolle der gesamten Serie auf.
4. Über **Modellvergleich** die Verfahren unter denselben Bedingungen vergleichen. **CSV exportieren** speichert eine Zeile pro erkanntem Ring.
5. In der laufenden Servervariante kann **Datei prüfen** ein eigenes Testbild oder ein kurzes MP4-Video auswerten. Ein synthetisches [Beispielbild](data/scratch.png) liegt bei.

## Architektur

```mermaid
flowchart TD
    Local["Browser oder CLI"] --> Decode["PNG, JPEG oder MP4"]
    Azure["Azure Queue und Blob Storage"] --> Worker["Container Apps Job"]
    Worker --> Decode
    Decode --> Detect["OpenCV · Kontur und Bohrung"]
    Detect --> Track["Zuordnung und Messfenster"]
    Track --> Align["Normalisierter Ringausschnitt"]
    Align --> ViT["ViT-Tiny · Blöcke 3 und 7"]
    ViT --> Memory["PatchCore · Referenzspeicher"]
    Align --> AE["Autoencoder · Rekonstruktion"]
    Memory --> Score["Kalibrierte Anomaliewerte"]
    AE --> Score
    Score --> Vote["Median pro Spur und Warnlogik"]
    Vote --> UI["Fehlerkarte und CSV"]
    Vote --> Blob["JSON im Ergebniscontainer"]
```

| Schwerpunkt | Konkrete Umsetzung |
| --- | --- |
| [Computer Vision](ringscope/geometry.py) | Konturhierarchie, Konzentrizität, affine Normalisierung und gültiger Messbereich |
| [Videoanalyse](ringscope/tracking.py) | PyAV, OpenCV, Bewegungsprognose, lineare Zuordnung, zeitliches Messfenster und Einzelentscheidung pro Spur |
| [Vision Transformer](ringscope/models/vit.py) | Vortrainierter ViT-Tiny mit PyTorch, Multi-Head Self-Attention und lokalen Deskriptoren aus zwei Blöcken |
| [PatchCore](ringscope/models/patchcore.py) | 6.720 gültige Patch-Deskriptoren, Auswahl von 768 Referenzen, Nachbarschaftsgewichtung und räumliche Fehlerkarte |
| [Autoencoder](ringscope/models/autoencoder.py) | 26 Trainingsepochen mit Gutbildern, gewichteter Rekonstruktionsfehler und räumlich geglättete Residuen |
| [Azure](ringscope/cloud/worker.py) | Azure Blob Storage, Queue Storage, wiederholbare Aufträge, Fehlerwarteschlange und Managed Identity |
| [Bereitstellung](infra/main.bicep) | Azure Container Registry, ereignisgesteuerter Container Apps Job und rollenbasierte Zugriffe mit Bicep |
| [Qualitätssicherung](.github/workflows/inspection.yml) | pytest, Ruff, mypy, Playwright, Azurite, Docker und Infrastrukturprüfung |

## Messergebnisse

Die Beispiele sind vollständig synthetisch. Sie simulieren Kratzer, Haarrisse, Vertiefungen und Flecken. Die Trainingsdaten der Anomalieerkennung enthalten ausschließlich Gutteile. Die allgemeinen ViT-Gewichte sind vortrainiert. Eine SVG- oder Textmarkierung fließt nicht als Eingabe in die Modelle ein.

| Auswertung | Ergebnis |
| --- | --- |
| Bildtest mit wechselnder Belichtung, Unschärfe und Kompression | Das erweiterte Training reduziert die Fehlalarme der Kombination von 25 auf 0 bei 48 Gutteilen. 46 von 48 Fehlerteilen werden automatisch aussortiert. Zwei Haarrisse gehen zur Nachprüfung. |
| Standardvideo | 181 Bilder, 72 Messungen, zwölf Ringe, fünf erkannte Fehlerteile und sieben korrekte Gutteile |
| Kurze Reflexionen | Der Maximalwert löst bei sieben von sieben Gutteilen Fehlalarm aus. Der zeitliche Median löst bei keinem dieser sieben Teile Fehlalarm aus. |
| Drei neue Videos mit anderen Aufnahmebedingungen | Alle 48 Teile werden zeitlich zugeordnet. Von 24 Gutteilen werden zwölf fälschlich aussortiert und zwölf zur Nachprüfung markiert. |

**Die wichtigste Grenze ist die Aufnahmequalität.** Der erweiterte PatchCore-Zweig allein ist beim veränderten Einzelbildtest stärker als die Kombination. Bei dauerhaftem Glanz versagt auch der zeitliche Median. Die Rohwerte, Fehlfälle und die nachträglich ergänzte Warnregel sind im [Messprotokoll](docs/evaluation.md) dokumentiert. Das Projekt ist ein Demonstrator ohne Maschinenansteuerung und ohne Freigabe für eine Produktionslinie.

## Cloud-Prüfung

Der lokale Integrationstest nutzt die echten Azure Storage SDKs gegen Azurite. Er prüft Bild und Video, doppelte Zustellung, ungültige Auftragsschlüssel und abweichende Dateiinhalte. Die CI kompiliert die Bicep-Datei und prüft das erzeugte ARM-Template. Ein kostenpflichtiger Azure-Rollout wird durch die Standard-CI nicht ausgelöst. Die Anleitung zur separaten Bereitstellung und die noch offenen Betriebspunkte stehen in [Azure-Batchverarbeitung](docs/azure.md).

**Die Demo enthält keine Kundendaten und keine realen Fertigungsaufnahmen.** Die Ergebnisse belegen ausschließlich das hier beschriebene Testverfahren.
