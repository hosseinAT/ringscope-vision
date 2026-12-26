# RingScope Vision

**Bild- und Videoanalyse für die Qualitätsprüfung von Metallringen am Förderband.** Ein Vision Transformer extrahiert lokale Merkmale. Eine PatchCore-Variante vergleicht sie mit geprüften Gutmustern. Ein Faltungsautoencoder bewertet die Rekonstruktionsfehler. Das System verknüpft die Beobachtungen über mehrere Bilder zu einer Entscheidung pro Ring.

![Prüfoberfläche mit Laufbild und lokalisierter Oberflächenabweichung](docs/overview.png)

## Start mit Docker

Mit Docker Desktop und Linux-Containern unter Windows `Start-Demo.cmd` ausführen. Unter Linux im Projektverzeichnis `docker compose up --build --wait` aufrufen. Nach dem ersten Build [die lokale Prüfansicht öffnen](http://127.0.0.1:8051).

Die Testdaten sind vollständig synthetisch. Die Azure-Integration umfasst Blob Storage, Queue Storage, einen Worker, Bicep und einen Test mit Azurite. Die Bereitstellung in einem echten Azure-Abonnement ist ein separater Schritt.
