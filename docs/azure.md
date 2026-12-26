# Azure-Batchverarbeitung

## Aufbau und Prüfumfang

Ein Uploader legt eine synthetische Eingabedatei im Container `frames` ab und übergibt ihren SHA-256-Inhaltsschlüssel an die Warteschlange `inspections`. Ein ereignisgesteuerter Container Apps Job verarbeitet maximal eine Nachricht je Ausführung. Das Ergebnis wird als JSON in `reports` abgelegt. Es enthält technische Messwerte und Kennungen. Browser-Vorschaubilder und Fehlerkarten sind im Cloud-Ergebnis deaktiviert.

```mermaid
flowchart TD
    Source["Lokaler Uploader"] -->|Datei| Input["Blob Storage · frames"]
    Source -->|Inhaltsschlüssel| Queue["Queue Storage · inspections"]
    Queue -->|Skalierung| Job["Container Apps Job"]
    ACR["Azure Container Registry"] -->|Containerimage| Job
    Job -->|Eingabe lesen| Input
    Job -->|Erfolg| Results["Blob Storage · reports"]
    Job -->|Fehler| Poison["Queue · inspection-errors"]
    Job -->|Quittung| Queue
```

Der SDK-Ablauf mit Bild und Video wurde gegen **Azurite 3.35.0** geprüft. Die Infrastruktur wurde mit **Bicep CLI 0.38.5** kompiliert. Der ARM-Vertrag wird zusätzlich programmgesteuert geprüft. Eine Bereitstellung in einem echten Azure-Abonnement, die Ausführung des Scalers und ein produktiver Kundenbetrieb sind mit diesen Tests nicht belegt.

## Zustellung und Fehler

- Die [Worker-Implementierung](../ringscope/cloud/worker.py) erlaubt nur Inhaltsschlüssel mit genau 64 hexadezimalen Zeichen. Die Nachricht kann kein fremdes Ziel und keinen Dateipfad vorgeben. Die Größenbegrenzung gilt beim Einlesen und beim Download. Der Inhalt wird gegen den Schlüssel geprüft.
- Der Ergebnisname ist `<Modellkennung>/<Inhaltsschlüssel>.json`. Die Modellkennung ist ein verkürzter Fingerabdruck des trainierten Detektors. Ein bedingtes Anlegen ohne Überschreiben verhindert zwei Ergebnisdateien für den gleichen Schlüssel. Bei doppelter Zustellung kann die Berechnung teilweise doppelt stattfinden.
- Der Worker löscht die Nachricht nach erfolgreicher Speicherung oder vorhandener Ergebnisdatei. Bei einem temporären Fehler gilt zunächst die Sichtbarkeitssperre von 600 Sekunden. Die maximale Ausführungszeit des Cloud-Jobs beträgt 480 Sekunden.
- Ungültige Eingaben werden sofort in die Fehlerwarteschlange gemeldet. Bei anderen Fehlern geschieht das ab der dritten Entnahme. Die Fehlermeldung enthält einen abgeleiteten Verweis, Fehlergruppe und Versuchszähler. Das Schreiben der Fehlernachricht und das Löschen der Originalnachricht sind getrennte Operationen. Die Fehlerwarteschlange kann Duplikate enthalten.
- Das Ergebnis ist pro Modellkennung und Eingabe eindeutig. Bei einer Änderung ausschließlich an der Entscheidungslogik sollten Ergebnisse neu versioniert oder eine getrennte Umgebung eingerichtet werden.

## Lokaler Integrationstest

Nach [Vorbereitung](development.md) in der gleichen Umgebung ausführen. Erforderlich sind Node.js 22 oder 24, OpenSSL und freie lokale Ports 10000–10002.

```bash
npm install --prefix runtime/azurite --no-audit --no-fund --ignore-scripts azurite@3.35.0
PATH="$PWD/runtime/azurite/node_modules/.bin:$PATH" bash scripts/azure_local.sh
```

Das Skript erzeugt für jeden Lauf ein zufälliges Testkonto-Passwort, startet Azurite auf Loopback und entfernt die temporären Daten nach dem Test. Die lokale Kontoanmeldung ist auf den fest konfigurierten Testnamen und lokale URLs begrenzt. Es werden keine echten Azure-Zugangsdaten benötigt.

Der [Integrationstest](../scripts/azure_probe.py) übergibt ein Bild und ein Video jeweils zweimal, erwartet genau zwei Ergebnisblobs und prüft zusätzlich einen ungültigen Schlüssel und eine falsch zugeordnete Eingabe.

## Infrastruktur als Code

[main.bicep](../infra/main.bicep) enthält ein Storage-Konto ohne öffentlichen Blobzugriff und ohne Shared-Key-Zugriff, eine Benutzeridentität, Container Registry, Container-Apps-Umgebung und einen optional aktivierten Job. Die auf Eingabe- und Ausgabecontainer, die beiden Queues und die Registry begrenzten Rollen verwenden die Managed Identity des Jobs. Das Image wird aus der eigenen Registry geladen. Die Skalierung ist auf maximal drei gleichzeitige Ausführungen eingestellt.

```bash
mkdir -p runtime
bicep build infra/main.bicep --outfile runtime/main.json
python scripts/check_infra.py runtime/main.json
```

Die Standard-CI stellt keine Ressourcen bereit. Das [Bereitstellungsskript](../infra/deploy.sh) benötigt eine separat freigegebene Azure-Umgebung, die Azure CLI mit Bicep, eine existierende dedizierte Ressourcengruppe sowie Rechte für Ressourcen, Rollen und ACR Builds.

```bash
export RS_GROUP='eigene-testressourcengruppe'
export RS_SUBSCRIPTION='eigene-abonnement-id'
export RS_TAG='demo-v1'
bash infra/deploy.sh
```

Der Aufruf führt zunächst nur `what-if` aus. Erst `RS_APPLY=yes bash infra/deploy.sh` aktiviert die kostenpflichtige Bereitstellung, baut das Image und aktiviert danach den ereignisgesteuerten Job. Die Rollenvergabe kann zeitverzögert wirksam werden. Die Kosten, Region, Netzfreigaben, Bereitstellungsrechte und eine spätere Entfernung der Ressourcen müssen vor einer echten Nutzung geklärt sein.

Für einen Test nach erfolgter Bereitstellung benötigt die lokale Azure-Identität separat Schreibzugriff auf Eingabecontainer und Eingangsqueue. `RS_ACCOUNT` ist der ausgegebene Storage-Kontoname. Die interaktive Anmeldung erfolgt außerhalb der Anwendung. Der Worker erhält die Client-ID der Managed Identity über `RS_IDENTITY`.

```bash
export RS_ACCOUNT='kontonameausdemdeployment'
python -m ringscope submit data/scratch.png
```

Der Zielwert der Lifecycle-Regel für Eingabeblobs beträgt standardmäßig zwei Tage. Ausgaben haben keine automatische Löschregel. Der Entwurf setzt authentifizierte öffentliche Dienstendpunkte ein. Private Endpoints, Netzwerksegmentierung, Monitoring, Löschkonzept, Lasttests und ein vollständiger Betriebsnachweis bleiben für eine reale Umgebung offen.

[Referenzen zu Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/tutorial-event-driven-jobs) · [Skalierung](https://learn.microsoft.com/en-us/azure/container-apps/scale-app) · [Azurite](https://learn.microsoft.com/en-us/azure/storage/common/storage-use-azurite) · [Azure-Rollen](https://learn.microsoft.com/en-us/azure/role-based-access-control/built-in-roles)
