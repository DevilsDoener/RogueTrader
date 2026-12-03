# AGENTS.md — verbindlicher Einstiegspunkt

Dieses Dokument ist der Einstieg für jede Arbeit in diesem Repository.
Es ist bewusst kurz: es legt die Rangfolge der Dokumente, die Zuständigkeiten
und die Testpflichten fest und verweist für alles Fachliche auf die
jeweiligen Fachdokumente.

## Dokumentenrangfolge

Bei Widersprüchen gilt von oben nach unten:

1. Direkte Anweisungen des Projektinhabers in der laufenden Sitzung.
2. Dieses `AGENTS.md`.
3. Die aktiven Fachdokumente unter „Zuständigkeiten“.
4. Der tatsächliche Code, die Schemas und die Tests.
5. Alles Übrige (Specs, Pläne, Brainstorms, datierte Prüfberichte) — **nicht
   verbindlich**, nur Historie.

Historische Dokumente erklären, *warum* etwas so geworden ist. Sie sind kein
Auftrag und keine gültige Beschreibung des Ist-Zustands. Sie tragen einen
Hinweis am Dateianfang. Dazu gehören:

- `.superpowers/brainstorm/` (lokal, nicht eingecheckt)
- datierte Prüf- und Kalibrierberichte in `docs/` (`*-2026-*.md`)
- `00-FORTSCHRITT.md` — betrifft ausschließlich die Regelwerk-Wissensbasis
  unter `content/`, nicht die Anwendung.

## Zuständigkeiten

| Thema | Verbindliches Dokument |
|---|---|
| Architektur, Designsystem, Berechtigungen, Projektgrenzen | `.claude/skills/project-conventions/SKILL.md` |
| Feld-/Overlay-Konventionen der Bögen | `docs/charakterbogen-feld-anforderungen.md` |
| Layoutquellen, Bereiche, Vorlagen, Darstellungsmetadaten | `docs/sheet-layout.md` |
| Kalibrierung, Fixtures, Manifest | `docs/sheet-calibration.md` |
| Synchronisierte Charakterwerte | `docs/characteristic-sync.md` |
| Berechnete Bewegungsfelder | `docs/movement-calculation.md` |
| Zuordnung der Fertigkeitskästchen (gelöst, Migration 0007) | `docs/checkbox-row-mapping.md` |
| Wiki-Kapitel: Liste, Reihenfolge, Slug, Gruppierung | `wiki/manifest.py` |
| Charakter-Netzwerk (Figuren, Verbindungen, Sichtbarkeit) | `docs/charakter-netzwerk.md` |
| Betrieb, Deployment, Backup, Kontowiederherstellung, Sicherheits-Header, Login-Schutz | `docs/operations.md` |
| Akamai-Linode, Caddy, SSH-Deploy und Spielstandumzug | `docs/deployment-akamai.md` |
| Einrichtung, CI (Abschnitt „CI“), Abnahmeliste, Projektüberblick | `README.md` |
| Regelwerk-Wissensbasis (`content/`) | `00-FORTSCHRITT.md` |

## Grundregeln

- **Keine Feld-IDs ändern.** Sie sind persistente Datenschlüssel. Verschieben
  und Umgestalten ja, Umbenennen nur mit gesonderter Datenmigration.
- **Layout nur an der Quelle ändern:** `sheets/layouts/*.json` bearbeiten, dann
  `.venv/Scripts/python.exe -m sheets.layout` ausführen. Direkt geänderte
  `sheets/data/*.json` werden beim nächsten Generieren überschrieben (ein
  `PreToolUse`-Hook verweigert Agenten-Edits dort).
- **Berechtigungsgrenzen sind die folgenreichste Fehlerklasse.** Änderungen an
  `services.py` und `permissions.py` (`accounts/`, `sheets/`), an den Views und
  Mixins (`core/mixins.py`), an `accounts/middleware.py` und am Login-Schutz
  (`accounts/throttle.py`, `accounts/devices.py`) halten die in
  `project-conventions` beschriebenen Grenzen exakt ein.
- **`.env` wird nicht von Agenten bearbeitet** (ein `PreToolUse`-Hook verweigert
  das). `.env.example` ist die dokumentierte Vorlage.
- **Keine festen Gesamtzahlen in aktive Dokumente schreiben.** Feld- und
  Checkbox-Zahlen stehen in den Schemas, im Kalibrier-Manifest und in den Tests;
  nur datierte Prüfberichte halten ihre historischen Zahlen fest.
- **Fremde Dateien nicht anfassen und nicht einchecken:** `Notizbuch öffnen.onetoc2`
  (OneNote). `graphify-out/` ist der generierte Wissensgraph (Abschnitt
  „Wissensgraph“): nicht von Hand bearbeiten, nie einchecken.
- **Agenten-Werkzeuge doppelt gepflegt:** `.claude/` (Claude Code) und
  `.agents/` + `.codex/` (Codex) enthalten dieselben Skills
  (`.claude/skills/*/SKILL.md` ↔ `.agents/skills/*/SKILL.md`, bis auf den
  Pfad des Nachbar-Skills), Review-Agents (`.claude/agents/*.md` ↔
  `.codex/agents/*.toml`, dort steht der Text unverändert in
  `developer_instructions`) und MCP-Server (`.mcp.json` ↔
  `.codex/config.toml`). Wer eine Seite ändert, zieht die andere nach;
  `.claude/` ist die Vorlage. Die Hooks in `.claude/settings.json` (Sperren für
  `.env` und `sheets/data`, graphify-Hinweis vor Suchen und Lesen) haben auf der
  Codex-Seite keine Entsprechung.

## Tests

Während der Arbeit schnell prüfen — nur die betroffene App, oder alles ohne
Browsertests (Marker `e2e`, gesetzt in `tests/e2e/conftest.py`):

```bash
.venv/Scripts/python.exe -m pytest -q sheets/tests
.venv/Scripts/python.exe -m pytest -q -m "not e2e"
```

Vor Build, Push und Abschluss immer die vollständige Suite, einschließlich
Browser- und Sichtprüfungen:

```bash
.venv/Scripts/python.exe -m pytest -q
```

Vor jedem Commit zusätzlich das Linting (Ruff, Konfiguration in `ruff.toml`;
nur `ruff check`, **kein** `ruff format`):

```bash
.venv/Scripts/python.exe -m ruff check .
```

Bei Layoutänderungen zusätzlich:

```bash
.venv/Scripts/python.exe -m sheets.layout --check
```

Es gibt keinen Hook, der die Tests automatisch startet: nach Änderungen an
`accounts/`, `core/`, `sheets/`, `wiki/` oder `network/` die Tests der
betroffenen App von Hand ausführen.

Behauptungen wie „fertig“, „grün“ oder „behoben“ erst nach einem tatsächlich
gelaufenen Kommando mit sichtbarer Ausgabe.

## Wissensgraph (graphify)

`graphify-out/` hält einen Wissensgraphen über Code und Projektdoku. Knoten
sind Module, Klassen, Funktionen und Begriffe aus der Doku, Kanten sind
Aufrufe, Importe und Verweise; dazu kommen Communities zusammengehöriger
Teile. Was hineinkommt, regelt `.graphifyignore`. Das Regelwerk unter
`content/` gehört nicht dazu. Der Ordner wird erzeugt und steht in
`.gitignore`.

- Bei Fragen zum Code zuerst den Graphen abfragen, sofern
  `graphify-out/graph.json` existiert: `graphify query "<Frage>"`, für
  Beziehungen `graphify path "<A>" "<B>"`, für einen einzelnen Begriff
  `graphify explain "<Begriff>"`. Das liefert einen kleinen Ausschnitt statt
  ganzer Dateien.
- `graphify-out/GRAPH_REPORT.md` nur für den Architekturüberblick lesen oder
  wenn die Abfragen nicht genug liefern.
- Der Graph dient der Orientierung. Er ist kein verbindliches Dokument: Die
  Datei, die man ändert, wird trotzdem gelesen, und bei Widerspruch gelten Code
  und Fachdokumente.
- Nach Codeänderungen hält `graphify update .` den Graphen aktuell (nur AST,
  ohne LLM-Kosten). Im Haupt-Checkout erledigen das lokale Git-Hooks
  (`post-commit`, `post-checkout`) nach jedem Commit und Branchwechsel; in
  Worktrees laufen sie nicht. Geänderte Doku braucht `/graphify --update`.
- `/graphify` startet den installierten graphify-Skill.
