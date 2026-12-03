# Rogue Trader auf Akamai Linode

Die Anleitung setzt eine Ubuntu-24.04-LTS-VM mit eigener öffentlicher IPv4 und IPv6 voraus.
Caddy nimmt HTTPS auf der Hauptdomain an. Gunicorn bindet im Compose-Serverprofil an
`127.0.0.1:8000` und vertraut für die Client-Adresse nur dem lokalen Proxy. Caddy sieht
die Verbindung im Linux-Hostnetz direkt und ersetzt die Forwarding-Header.
Der normale lokale Compose-Start verwendet weiterhin nur den Portal-Service.

## VM anlegen

1. Im Cloud Manager eine Shared-CPU-Linode mit mindestens 2 GB RAM und Ubuntu 24.04 LTS in
   Frankfurt oder einer nahen EU-Region anlegen. Den öffentlichen SSH-Schlüssel bei der
   Erstellung hinterlegen. Das Root-Kennwort als Rückfall für die Cloud-Konsole aufbewahren.
2. Linode Backups aktivieren. Der Dienst ist kostenpflichtig. Die SQLite-Snapshots zusätzlich
   regelmäßig auf einen anderen Speicher kopieren und eine Wiederherstellung prüfen.
3. Eine Cloud Firewall anhängen. Eingehend standardmäßig verwerfen, ausgehend erlauben.
   TCP 22 nach Möglichkeit auf deine Quell-IP begrenzen. TCP 80, TCP 443 und UDP 443 erlauben.
   Die Regeln für IPv4 und IPv6 hinterlegen.

## Ubuntu einrichten

Den öffentlichen Schlüssel und `scripts/server/bootstrap.sh` auf die VM übertragen
und im initialen Root-Login ausführen. In den Beispielen heißt der Deploy-Benutzer `rtdeploy`.

```bash
bash bootstrap.sh rtdeploy /root/owner.pub
```

Das Skript richtet Docker mit Compose aus dem offiziellen Docker-Repository, UFW,
Fail2ban, automatische Ubuntu-Sicherheitsupdates und Europe/Berlin ein. Der Deploy-Benutzer
ist Mitglied der Docker-Gruppe und hat damit effektiv Root-Rechte. Verwende ihn nur für
diese VM und das Deployment.

In einem **neuen Fenster** die Anmeldung mit `ssh rtdeploy@SERVER` und
`docker info` prüfen. Erst danach im noch offenen Root-Fenster ausführen.

```bash
bash bootstrap.sh rtdeploy --harden-ssh
```

Die zweite Stufe deaktiviert SSH-Kennwort- und Root-Anmeldungen. Der normale Deploy-Benutzer
bleibt per Schlüssel erreichbar. Für Systemwartung steht die Akamai-Konsole zur Verfügung.

## DNS und Konfiguration

A und, wenn extern über IPv6 erreichbar, AAAA der Hauptdomain auf die VM setzen und die
Auflösung prüfen. Für einen optionalen www-Redirect auch `www` per CNAME oder A/AAAA
auf die VM zeigen lassen. Erst danach den Stack starten, damit Caddy ein öffentliches
Zertifikat beziehen kann.

Als Deploy-Benutzer die Datei `/opt/rogue-trader/.env` mit Modus 600 anlegen.
Den Schlüssel einmal mit `python3 -c 'import secrets; print(secrets.token_urlsafe(50))'`
erzeugen und beim Datenumzug einen neuen Schlüssel verwenden. Bestehende Spielerkonten
bestätigen sich danach erneut per Login.

```dotenv
DOMAIN=example.com
DJANGO_ALLOWED_HOSTS=example.com
PUBLIC_BASE_URL=https://example.com
DJANGO_DEBUG=false
DJANGO_SECRET_KEY=HIER_DEN_ERZEUGTEN_SCHLUESSEL_EINTRAGEN
ENABLE_HSTS=0
# Nur nach eingerichtetem www-DNS aktivieren:
# CADDY_WWW_CONFIG=/etc/caddy/www.caddy
```

Den SSH-Hostschlüssel vor dem ersten Deploy mit dem Fingerprint aus der VM-Konsole
abgleichen. Der Windows-Deploy verwendet den bekannten Hostschlüssel aus `known_hosts`.

## Erster Deploy mit dem bisherigen Spielstand

1. Den alten Container in Docker Desktop starten. Den letzten Spielabend abschließen und
   während der Übernahme keine weiteren Änderungen am alten Portal vornehmen.
2. Aus dem lokalen Haupt-Checkout eine konsistente Kopie erzeugen. Das Zielverzeichnis
   muss bereits existieren. Das Skript berechnet den Hash im Container und vergleicht ihn
   nach dem Kopieren. Datenbank und Manifest zusammen behalten.

```powershell
.\scripts\backup.ps1 -Destination 'D:\RogueTraderBackups'
```

3. Auf Windows den Deploy-Aufruf erst mit `-DryRun` prüfen und dann ausführen.
   Das Skript archiviert den Commit `HEAD` und überträgt ihn und die Kopie per SSH.
   Vor dem ersten Start verifiziert die VM die Prüfsumme, führt
   `PRAGMA integrity_check` aus und übernimmt die Datenbank in das Server-Volume.
   Der Portalstart führt die Migrationen aus.

```powershell
.\scripts\deploy-server.ps1 -Server SERVER -User rtdeploy -Domain example.com -BackupFile 'D:\RogueTraderBackups\db-YYYYMMDD-HHMMSS.sqlite3'
```

4. Nach dem Login auf der neuen Domain Figuren, Bogenwerte, Verbindungen und Änderungen
   prüfen. Ab dem Umzug nur noch auf dem Server spielen. Das alte Volume als
   Rückfallkopie behalten.

Für eine frische Kampagne `-InitializeEmpty` statt `-BackupFile` verwenden und
den ersten Admin anschließend auf der VM anlegen. Beim Spielstandumzug werden die
bestehenden Admin-Konten übernommen.

```bash
cd /opt/rogue-trader/current
docker compose -p rogue-trader --env-file ../../.env -f compose.yaml -f compose.server.yaml \
  --profile server exec portal python manage.py bootstrap_admin --username ADMINNAME
```

## Aktualisieren und prüfen

Bei späteren Deploys `-BackupFile` und `-InitializeEmpty` weglassen.
Der Deploy baut zuerst den neuen Stand, stoppt alte Schreibzugriffe, erstellt einen
geprüften Snapshot und startet die neue Version. Der Ablauf unterbricht das Spiel kurz.
Die Ausgabe und `predeploy-backup.log` im neuen Release nennen den Snapshotpfad und
seinen SHA-256-Hash. Die Linux-Releases liegen in `/opt/rogue-trader/releases`.
`current` wird nach erfolgreichem HTTPS-Healthcheck auf das geprüfte Release gesetzt.

Über eine externe Verbindung per IPv4 und IPv6 prüfen, dass HTTP auf HTTPS umleitet
und `https://example.com/healthz/` Status 200 liefert. Mit `curl -4` und
`curl -6` lassen sich die beiden Wege getrennt prüfen. Nach einem Login von
jedem Anschluss die `source_ip` im Auditlog mit der öffentlichen IP vergleichen.
Ein vom Client gesetztes `X-Real-IP` darf im Auditlog keinen Einfluss haben.

```bash
cd /opt/rogue-trader/current
docker compose -p rogue-trader --env-file ../../.env -f compose.yaml -f compose.server.yaml \
  --profile server exec -T portal tail -n 20 /data/logs/audit.log
```

Erst nach erfolgreicher HTTPS-Prüfung `ENABLE_HSTS=1` setzen und erneut deployen.
Die beiden Optionen für Subdomains und Preload bleiben standardmäßig aus.

## Backups und Rollback

Der Sidecar erzeugt tägliche SQLite-Snapshots unter `/data/backups` und rotiert sie
nach `BACKUP_KEEP_DAYS`. Die Snapshots vor Releases liegen separat unter
`/data/release-backups`. Prüfe freien Speicher und bewahre ausgewählte Stände
einschließlich der Prüfsummen außerhalb der VM auf. Die täglichen Backups entfernen
Anmeldesitzungen aus der Kopie. Spieler können sich nach einem Restore erneut anmelden.

Bei einem fehlgeschlagenen Deploy bleiben das vorige Release und der zugehörige
Snapshot verfügbar. Eine Datenbankrückkehr verwirft Änderungen seit dem Snapshot.
Zuerst die Logs prüfen und den laufenden Portal- und Backup-Service stoppen. Die
folgenden Befehle auf der VM ausführen, dabei Verzeichnis, Snapshotpfad und Hash
durch die Werte des gewünschten Releases ersetzen.

```bash
cd /opt/rogue-trader/releases/VORHERIGES_RELEASE
export PORTAL_IMAGE="rogue-trader-portal:server-$(cat revision)"
compose=(docker compose -p rogue-trader --env-file ../../.env
         -f compose.yaml -f compose.server.yaml --profile server)
"${compose[@]}" stop backup portal
"${compose[@]}" run --rm --no-deps -T portal python -c "$(cat scripts/server/restore-backup.py)" \
  SHA256 --replace --file /data/release-backups/RELEASE/db-YYYYMMDD-HHMMSS.sqlite3
"${compose[@]}" up -d --no-build --wait
curl --fail https://example.com/healthz/
ln -sfn "$PWD" /opt/rogue-trader/current
```

Das Restore-Skript prüft die Kopie vor dem Austausch und hält die ersetzte Datenbank
und etwaige SQLite-Sidecars als Recovery-Satz im Volume zurück. Erst nach geprüfter
Wiederherstellung alte Releases, Recovery-Sätze oder lokale Backups löschen.
