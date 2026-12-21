# AgentLab

AgentLab ist ein ausführbares, fortsetzbares und selbstoptimierendes Multi-Agenten-System in Python. Es zerlegt Aufgaben in einen Abhängigkeitsgraphen, erzeugt spezialisierte Agenten, verifiziert Ergebnisse unabhängig, lernt aus Fehlern, speichert Erfahrungen dauerhaft und optimiert seine Policy anhand reproduzierbarer Messungen.

- **Version:** 0.1.0
- **Abhängigkeiten:** nur Python ≥ 3.10 Standardbibliothek
- **Standard-Backend:** deterministisches Offline-Referenzmodell (kostenlos, lokal, ohne Netzwerk)
- **Optional:** jedes OpenAI-kompatible Modell per Umgebungsvariablen; getestet mit lokalem llama.cpp und `Qwen2.5-1.5B-Instruct`

## Schnellstart

Ohne Installation im Projektverzeichnis:

```bash
python3 -m agentlab init
python3 -m agentlab run "What is (13 + 7) * 5 - 12 / 4?"
python3 -m agentlab run "Complete all parts. Report as part1=<answer> | part2=<answer> | part3=<answer> .
(1) Calculate: (18 + 6) * 3 - 14 / 2.
(2) Analyze the text: \"Agents plan, verify, and learn.\"
(3) Data: 4, 9, 7, 10. Compute: total, mean, range."
```

Beispielausgabe (gekürzt):

```text
Task:   task_20261218-130109_d896ed
Status: completed
Answer: part1=65 | part2=word_count=5; sentence_count=1; longest_word=Agents | part3=total=30; mean=7.5; range=6
Usage:  tokens=366/21 (prompt/completion), model_calls=3, tool_calls=4, agents=4, cost_usd=0.0, backend_ms=0.47
```

Die Task-ID und die Token-/Zeitwerte können je nach Lauf variieren.

Installation in einer eigenen virtuellen Umgebung (optional; benötigt ggf. `setuptools` aus einer Paketquelle):

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
agentlab --help
```

In dieser Entwicklungs-VM war `pip install -e .` wegen PEP 668 (Systemumgebung) bzw. fehlendem `setuptools` in einer frischen venv nicht ausführbar. Der Wheel-Build wurde verifiziert:

```bash
python3 -m pip wheel . --no-build-isolation --no-deps -w dist/
```

## Wichtige Befehle

| Befehl | Zweck |
|---|---|
| `agentlab run "<ziel>" [--dry-run] [--tag TAG ...] [--dynamic-parallel] [--max-steps N --max-tokens N --max-parallel N ...]` | Aufgabe ausführen; Exit 0 = fertig, 2 = pausiert, 1 = Fehler; `--dry-run` zeigt Plan sowie Token- und Kosten-Schätzung ohne Modellaufruf; `--tag` setzt Task-Tags; `--dynamic-parallel` passt die Breite an Fehler/Latenz an; verifizierte Teilschritte werden per Hash aus dem Cache bedient |
| `agentlab run --from-file <datei\|-> [--dry-run]` | langes Ziel aus Datei oder stdin lesen; erzeugt denselben Plan wie direkte Eingabe |
| `agentlab run --template NAME --var KEY=VALUE ...` | gespeicherte Aufgaben-Vorlage mit `{platzhalter}` rendern und ausführen |
| `agentlab template add <name> --text TEXT\|--file DATEI` / `list\|show\|delete` | Prompt-Vorlagen speichern, aktualisieren, anzeigen und löschen |
| `agentlab plan show <task_id> [--json]` | Plan als ASCII-DAG mit Status, Abhängigkeiten und topologischer Reihenfolge anzeigen |
| `agentlab resume <task_id> [--max-tokens ... --max-steps ...]` | pausierte, unterbrochene oder fehlgeschlagene Aufgabe fortsetzen |
| `agentlab status [task_id] [--status X] [--search TEXT] [--tag TAG] [--follow] [--poll-interval S] [--json]` | Aufgabenliste (filterbar inkl. exaktem Tag-Filter) oder Checkpoint mit Teilschritten; `--follow` pollt eine Task bis zum Ende und stoppt bei Strg+C sauber mit Exit 130 |
| `agentlab task rename <task_id> [NEW_ID] [--goal TEXT]` / `task delete <task_id> [--yes]` | Task-ID/Ziel umbenennen oder Task mit Subtasks/Attempts/Events löschen; Queue-Jobs bleiben und verlieren nur den Ergebnis-Verweis |
| `agentlab config show [--max-tokens N ...] [--json]` | effektive Budgets, Policy, Backend und Router-Profile aus Argumenten, `agentlab.toml` und DB anzeigen; reproduzierbar |
| `agentlab trace <task_id> [--event-type T] [--subtask ID] [--format text\|jsonl] [--json]` | Ereignis- und Modellversuchsprotokoll, filterbar; `--format jsonl` schreibt ein gültiges JSON-Objekt je Ereigniszeile; Retry-Events nennen erwartet/erhalten, Attempts zeigen Seed und Herkunft |
| `agentlab export <task_id> <datei.md>` | Task mit Status, Antwort, Verifikation, Trace und Versuchen als Markdown-Bericht exportieren |
| `agentlab compare <task_id_a> <task_id_b> [--json]` | zwei Tasks vergleichen: Antwort-Diff, Token-Deltas und Verifikationsänderungen |
| `agentlab usage [--days N] [--cost-per-day] [--json]` | Versuche, Tokens und Kosten gesamt, je Tag und je Modell; `--cost-per-day` als ASCII-Tabelle |
| `agentlab knowledge add/list/search ...` | dauerhaftes Wissen verwalten; `--tag` filtert nach Tags, `list --min-confidence X` filtert nach Konfidenz |
| `agentlab knowledge conflicts [--kind K]` / `delete <kind> <key> --reason TEXT` / `audit` | Wissenskonflikte bei abweichendem Inhalt anzeigen, Löschung mit Grund protokollieren und Audit-Liste lesen |
| `agentlab memory errors\|reflections\|lessons [--sort decayed\|raw] [--query TEXT]\|prompts\|models [--role R]\|repairs [--by-signature]` | Fehlermuster, Reflexionen, Lehren (mit Abwertung, roh oder lexikalischer Suche), Statistiken inkl. Bootstrap-CI je Modell/Rolle und Reparaturstrategie-Häufigkeiten inkl. Quote je Fehler-Signatur |
| `agentlab models check [--json]` | kurzer Healthcheck pro Modellprofil mit Latenz; Fehler werden gemeldet statt abzubrechen |
| `agentlab memory export\|import <datei>` | Fehlermuster und Lehren als versioniertes JSON sichern und idempotent importieren |
| `agentlab queue add --goal "<ziel>"` / `--goal-file <datei|->` / `--batch <jsonl|->` / `--resume-task <id>` `[--label L] [--priority N] [--at ZEIT] [--json]` | dauerhafte Job-Queue mit optionalem Label und Priorität (`--priority`, Standard 0, höher startet zuerst, FIFO innerhalb gleicher Priorität); `--batch` liest ein JSON-Objekt `{goal, label?, priority?}` je Zeile und dedupliziert aktive Jobs; `--at` (ISO-8601 UTC oder Epoch-Sekunden) verhindert den Abruf vor dieser Zeit |
| `agentlab queue schedule <job_id> --at ZEIT [--json]` | Ausführung eines queued Jobs verschieben; er bleibt bis zum Zeitpunkt `queued` |
| `agentlab queue work --limit N [--until-done] [--time-limit S] [--max-steps 1] [--idle-sleep S] [--dead-letter-after N] [--webhook-url URL]` | Jobs abarbeiten; `--until-done` arbeitet bis kein abrufbarer Job mehr da ist und `--time-limit` stoppt neue Abrufe nach S Sekunden; SIGTERM beendet sauber und gibt den Lease frei; Step-/Zeitpausen werden automatisch erneut eingereiht; `--dead-letter-after N` (Standard 3) markiert einen Job nach N Fehlschlägen in `failed` als Dead-Letter (kein automatisches Endlos-Replay, manueller `queue retry` setzt Zähler und Grund zurück); Heartbeat-Fehler zählen hoch und warnen nach 3 Fehlern, ohne den Job zu verlieren; Idle-Sleep wartet ohne Busy-Loop; nach Job-Ende sendet ein optionaler Webhook (auch `AGENTLAB_WEBHOOK_URL`) ein `job_finished`-JSON per POST, Fehler blockieren nicht |
| `agentlab watch <datei> [--interval S --max-jobs N --max-polls N --timeout S --label L]` | Zieldatei beobachten und bei inhaltlicher Änderung einen deduplizierten Run-Job einreihen; Grenzen für den testbaren Durchlauf |
| `agentlab queue list [--status X] [--has-error] [--label L] [--sort id\|updated\|attempts\|priority] [--verbose]` | Jobs filtern, Priority/Label/Fehler/Dead-Letter/Lease-Status anzeigen |
| `agentlab queue stats [--by-day]` | Queue-Zahlen inkl. Status, Art, Label und Erstellungstag |
| `agentlab queue export <datei> [--json]` / `queue import <datei> [--json]` | offene Jobs (`queued`/`running`/`paused`) mit IDs, Payloads und Prioritäten zwischen Homes übertragen; Import ist idempotent (keine Duplikate, laufende/pausierte Jobs werden als `queued` neu eingereiht, ID-Konflikte werden remapped) |
| `agentlab queue events <job_id> [--limit N] [--json]` | forensische Job-Timeline (`job_events`: enqueued, claimed, heartbeat, heartbeat_failed, heartbeat_warning, reclaimed, finished, dead_letter, retried) anzeigen |
| `agentlab queue retry <id>\|--all-failed [--dry-run]\|cancel <id>\|--all-queued\|purge [--dry-run] [--json]` | Einzel- oder Batch-Retry/-Cancel, laufende Jobs kooperativ abbrechen, alte Jobs löschen oder als JSON-Vorschau zählen; Retry setzt Dead-Letter-Zähler und Fehlergrund zurück |
| `agentlab db vacuum [--json]` / `db export\|import <datei>` | SQLite nach Bestätigung kompaktieren; Tasks/Jobs als JSON-Snapshot sichern und wieder einlesen |
| `agentlab db retain [--attempts-days N] [--events-days N] [--job-events-days N] [--knowledge-days N] [--dry-run] [--vacuum] [--json]` | alte Rows per Alter begrenzen (0 = Tabelle behalten); laufende Tasks, offene Jobs und genutztes Wissen bleiben geschützt; optionales VACUUM kompaktiert danach |
| `agentlab archive export <datei.jsonl> [--older-than-days N] [--status S]` / `archive import <datei.jsonl>` / `archive move <datei.jsonl> [--older-than-days N] [--dry-run] [--no-vacuum]` | Tasks mit Teilschritten, Attempts und Events als JSONL archivieren, mit erhaltenen IDs wieder importieren; `move` verschiebt alte `completed`-Tasks in die Datei, löscht sie aus SQLite und kompaktiert die DB per VACUUM |
| `agentlab --profile NAME ...` / `agentlab profile set NAME [--max-tokens N ... --policy-json JSON]` / `list\|show\|delete` | benannte Budget-/Policy-Profile pro Home; `--profile` (oder `AGENTLAB_PROFILE`) liefert Vorgaben für `run` und `queue work` |
| `agentlab verify "<beispiel>"` / `[--goal TEXT \| --kind K --inputs JSON] --answer TEXT [--json]` | Einzelnen Verifier-Check per CLI ausführen; positional `<beispiel>` fragt die Antwort interaktiv ab (`Answer:`), `--answer` antwortet nicht-interaktiv; Exit 0 = bestanden, 1 = abgelehnt/Fehler; Verifier sind per Dekorator registriert und unterstützen Statistik (Varianz/Standardabweichung/Perzentile mit Toleranz), CSV (Zeilen/Spalten/Summen/Filter) und Regex (Längen-/ReDoS-Schutz) |
| `agentlab knowledge export\|import <datei>` | dauerhaftes Wissen als JSON sichern und übertragen |
| `agentlab backup <datei>` | konsistentes SQLite-Backup schreiben |
| `agentlab quickstart [--json]` | Home offline einrichten und einen ersten Lauf (`quickstart_demo`) zeigen; wiederholbar ohne Duplikate |
| `agentlab completion bash\|zsh` | statische Shell-Vervollständigung aus dem Parser mit allen Befehlen und Optionen ausgeben |
| `agentlab doctor [--fix] [--env] [--json]` | Python, Home, DB-Integrität, Backend, Queue und Sandbox prüfen; `--fix` repariert fehlende Home-Ordner, alte Job-Spalten und WAL-Dateien idempotent; `--env` listet gesetzte `AGENTLAB_*`-Variablen mit maskierten Schlüsseln und Tokens |
| `agentlab version [--json]` / `agentlab --version` | AgentLab-, Python- und SQLite-Version anzeigen |
| `agentlab evolve [--candidates N --repeats 3]` | Policy in isolierten Subprozessen gegen Dev-Split verbessern (gepaarte Baseline/Kandidat-Blöcke) |
| `agentlab benchmark [--repeats 3 --seed 20261218 --md BENCHMARKS.md] [--only T-S1,T-M1] [--task-timeout S --total-timeout S] [--jsonl datei.jsonl] [--compare alt.json] [--seeds 1,2,3,4,5]` | Offline-Benchmark inkl. Evolution/Skalierbarkeit; `--only` wählt Aufgaben, Zeitlimits brechen hängende Aufgaben ab, `--jsonl` schreibt einen Record je Zeile, `--compare` meldet Regressionen, `--seeds` mit `--repeats` schreibt Varianzbericht mit Laufzählung; Bericht enthält Kategorie-CIs mit Überlappung, Permutationstests mit Bonferroni-Hinweis und `verifier_profile` mit CPU/Peak-RSS je Verifier |
| `python3 scripts/reproduce_check.py --write` / `python3 scripts/reproduce_check.py [--json]` | Reproduzierbarkeitsmanifest (Hashes von Code, Korpus und Ergebnisdateien) schreiben oder prüfen; Exit 1 bei Abweichung |
| `python3 scripts/check_doc_links.py` | alle relativen Markdown-Links prüfen; Exit 1 bei totem Link |
| `make test` | Unit-Tests und Smoke-Benchmark in einem Befehl mit korrektem Exit-Code; Einzelziele `make benchmark`, `make coverage`, `make doc-links`, `make changelog` |
| `python3 scripts/coverage_html.py [--out build/coverage_html]` | trace-basierte HTML-Abdeckung ohne Zusatzpaket; Index und Dateiseiten markieren fehlende Zeilen |
| `python3 scripts/precommit_check.py` | lokale Pre-Commit-Prüfung: Tests und Struktur von `SOURCE_CODE.md`; Exit 1 bei Fehler (als Git-Hook verlinkbar) |
| `python3 scripts/changelog.py [--out CHANGELOG.md]` | deterministisches Markdown-Changelog aus git-Commits |
| `agentlab benchmark-online --base-url URL --model NAME [--repeats 1]` | echte LLM-Evaluation auf Korpus + Freitextaufgaben, schreibt `BENCHMARKS_ONLINE.md` |
| `agentlab stress` | Skalierbarkeit über Teilezahl und Parallelbreite |
| `agentlab policy show\|reset` | aktive Policy und Modell-Statistiken |
| `agentlab init [--force]` | Home-Verzeichnis und Datenbank initialisieren; ein bestehendes Home bleibt ohne `--force` unverändert, `--force` ersetzt die DB erst nach Bestätigung |

Optional liest `--config PATH` (oder `./agentlab.toml`) Budgets unter `[budget]`, Policy unter `[policy]` (`explore`, `prompt_strategy`) und Backend-Werte unter `[backend]` (`base_url`, `model`, `api_key`, `model_quality`, `timeout_s`, `local`, Kosten je 1k, `price_profile`) mit stdlib `tomllib`. Explizite CLI-Flags überschreiben die Datei; `AGENTLAB_*`-Umgebungsvariablen haben Vorrang vor `[backend]`. `config show` maskiert sensible Backend-Werte. Experimente der Iterationen lassen sich mit `agentlab.experiments.add_experiment(pfad, eintrag)` als validiertes JSON-Archiv (Hypothese, Änderung, Metrik, Messwert) ablegen. Export-, Import- und Backup-Pfade dürfen keine `..`-Segmente enthalten. JSON-Importe sind auf 1.000.000 Bytes begrenzt und werden vor dem Parsen abgelehnt, wenn sie zu groß sind; Wissensinhalte sind auf 6000 Zeichen begrenzt. `AGENTLAB_SQLITE_BUSY_TIMEOUT_MS` setzt das SQLite-`busy_timeout` (0 bis 600000 ms, Standard 30000; ungültige Werte werden abgelehnt). `backup` prüft die Kopie per `PRAGMA quick_check`. Global gelten `--home <verzeichnis>` (vor dem Unterbefehl) oder `AGENTLAB_HOME`; Standard ist `~/.agentlab`. Globales `--yes` überspringt Bestätigungen für destruktive Befehle (`queue purge`, `queue retry --all-failed`, `queue cancel --all-queued`, `db vacuum`, `db retain`, `archive move`); ohne Flag bleibt die Bestätigung aktiv. Globales `--quiet` unterdrückt normale Textausgabe, `--verbose` ergänzt Diagnosezeilen; `--json` und `--format jsonl` bleiben dabei byte-gleich. Textausgabe fällt bei `NO_COLOR=1`, `AGENTLAB_ASCII=1` oder schmalen Terminals (`COLUMNS`, unter 80 Spalten werden Zeilen gekürzt) auf ASCII zurück; `--json` und `--format jsonl` entfernen ANSI-Escapes und Steuerzeichen aus allen Zeichenketten. Einheitliche Exit-Codes: `0` Erfolg, `1` Fehler (inkl. Nutzungsfehler), `2` Pause (Step-/Zeit-Slice oder Benutzerabbruch), `3` Budgetpause, `4` Lease-Verlust in `queue work`; Strg+C liefert `130`. Jeder CLI-Fehler nennt mit `Next:` den nächsten sinnvollen Befehl, z. B. `agentlab resume <task_id>` bei Pause/Budget oder `agentlab queue list --verbose` bei Lease-Verlust. Datenbank: `<home>/agentlab.db`. Für die Code-Sandbox gilt `AGENTLAB_SANDBOX_ISOLATION=auto` (Standard: Namespace- und Seccomp-Isolation, wenn beides verfügbar ist, sonst Prozess-Sandbox), `strict` (verweigert Ausführung ohne Namespaces und Seccomp) oder `off` (nur Prozess-Sandbox). Sandbox-Code darf `random` importieren; der Zufallsgenerator läuft im Kindprozess und startet reproduzierbar mit Seed 0 (kein Einfluss auf den Elternprozess), `random.seed(...)` bleibt möglich. Die AST-Allowlist erlaubt sichere Comprehensions, `match`-Muster und Walrus-Ausdrücke und blockt Klassenmuster, private Captures, Lambda/Yield in Comprehensions sowie verbotene Namen. Timeout-Fehler nennen verstrichene Zeit und Limit (`OperationTimeout` ist zugleich `TimeoutError`). Sandbox-Fehler maskieren Host-Pfade per Regex/Präfix als `<home>`, `<repo>`, `<tmp>` und `<cwd>`.

### Langläufer und Fortsetzung

```bash
# Aufgabe in Ein-Schritt-Slices in die Queue geben und unbeaufsichtigt abarbeiten:
python3 -m agentlab queue add --goal "$(cat aufgabe.txt)"
python3 -m agentlab queue work --limit 50 --max-steps 1
# Bei Step-/Zeit-Slice wird automatisch ein Resume-Job eingereiht.
# Budgetpausen (Token/Kosten/Agenten) werden bewusst nicht automatisch wiederholt.
python3 -m agentlab resume <task_id> --max-tokens 40000 --max-agents 128
```

Jeder Teilschritt, jeder Modellversuch und jedes Ereignis ist in SQLite gespeichert. Ein Neustart nach Absturz setzt `running`/`failed`-Teilschritte zurück und verwendet `done`-Ergebnisse weiter.

## AgentLab mit einem echten Modell nutzen (optional)

Das Standard-Backend versteht strukturierte Aufgaben und bekannte Code-Rezepte. Für offene Aufgaben oder echte LLM-Qualität wird ein OpenAI-kompatibler Endpunkt ergänzt:

```bash
export AGENTLAB_BASE_URL="http://127.0.0.1:11434/v1"   # z. B. lokales Ollama
export AGENTLAB_MODEL="qwen2.5:7b-instruct"             # tatsächlich installiertes Modell
export AGENTLAB_API_KEY=""                             # optional, wird nie geloggt
export AGENTLAB_LOCAL=1                                # 1 = kostenlos/lokal
# Kostenpflichtige Endpunkte: Preise pro 1k Tokens setzen und Budget erlauben:
# export AGENTLAB_PROMPT_COST_PER_1K=...
# export AGENTLAB_COMPLETION_COST_PER_1K=...
# Oder benannte Preisstufen (USD pro 1k Tokens) und eine auswählen:
# export AGENTLAB_PRICE_PROFILES="cheap=0.01,0.02;premium=1.5,2.5"
# export AGENTLAB_PRICE_PROFILE="premium"
# python3 -m agentlab run --max-cost-usd 0.50 "..."
```

Der Router wählt zwischen `offline-v1` und dem API-Modell anhand von Qualität, beobachtetem Erfolg, Kosten und Latenz. Bei `--max-cost-usd 0` werden kostenpflichtige Modelle blockiert. Der Adapter ergänzt für echte Modelle knappe Formatregeln je Aufgabentyp und extrahiert Code aus Markdown-Fences.

### Getestete lokale Online-Evaluation (R-01)

In Iteration 6 lief `Qwen2.5-1.5B-Instruct` (Q4_K_M) über `llama-server` b13435 auf CPU (2 Threads, Kontext 2048, 1 Slot). Die Schritte sind in [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md) dokumentiert; Modell und Binärdatei liegen ignoriert unter `.llm/` (nicht im Repository).

```bash
# Server starten (Beispiel; Pfade ggf. anpassen):
LD_LIBRARY_PATH=.llm/llama/llama-b13435 .llm/llama/llama-b13435/llama-server \
  -m .llm/models/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --host 127.0.0.1 --port 11434 -c 2048 -t 2 -np 1 --no-webui
# In einem zweiten Terminal:
python3 -m agentlab benchmark-online --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5-1.5b-instruct --repeats 1 --seed 20261218 \
  --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md
```

> Hinweis: Der aktuelle Korpus hat 100 Aufgaben (20 Dev, 80 Test), der Standard-Onlinesatz umfasst 100 Aufgaben (80 Korpus-Test + 20 Freitext, FT-1 bis FT-20). Die folgende Messung aus Iteration 6 nutzte 10 Freitextaufgaben (30 Aufgaben) und bleibt als historischer Messwert unverändert.

Gemessen wurden 30 Aufgaben (20 Korpus-Testaufgaben + 10 neue Freitextaufgaben mit deterministischen Rubrics), Temperatur 0.0, eine Wiederholung, echte `usage`-Tokens:

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Wanduhr Mittel (ms) | Fehlerquote | Kosten (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Einzelagent (`single`) | 36,7 % | 0,378 | 284,2 | 775,2 | 2.569 | 0,0 % | 0 |
| AgentLab (`agentlab`) | 43,3 % | 0,517 | 1.387,2 | 3.201,3 | 17.216 | 13,3 % | 0 |

AgentLab verbesserte Erfolg (+6,7 Prozentpunkte) und Qualität (+0,139), kostete aber 4,88-mal so viele Tokens und 6,70-mal so viel Wanduhrzeit. Auf Freitext war es schlechter (70 % vs. 80 %); die 95-%-Konfidenzintervalle überlappen. Details, Fehleranalyse und Grenzen: [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md).

## Architektur in Kürze

- **Planner:** strukturierte Zerlegung für Code-Specs, nummerierte Multi-Part-Aufgaben und Einzeloperationen (inkl. Einheiten, Datum, Prozent); optionaler LLM-Planner mit strikter JSON-/DAG-Validierung; deterministische Plan-Reparatur bei Teilschrittfehlern (`reclassify`, `split`, `escalate_general`, begrenzt durch `--max-replans`, Standard 2).
- **AgentFactory:** pro Teilschritt Rolle, Prompt und minimale Tool-Liste (`Quantitative Analyst`, `Text Analyst`, `Text Transformer`, `Data Analyst`, `Logical Reasoner`, `Software Engineer`, `Integrator`, `Generalist`).
- **Worker:** Best-of-k-Parallelkandidaten, unabhängige Verifikation, Mehrheitsvotum, Feedback-Retries, Reflexionen und Lehren.
- **Verifier:** sicherer AST-Rechner, Text-/Datensatz-/Logik-Neuberechnung, Einheitenumrechnung mit Dimensionsprüfung und Präfixen (`µs/ms/s/min/h/d`, `B/KB/MB/GB/TB`), ISO-Datumsrechnung inkl. Zeitzonen-Offsetdifferenz, Prozent/Rabatt/einfache und jährliche Zinseszinsrechnung, Statistik (Varianz/Stddev/Perzentile), CSV-Tabellenmetriken, Regex (find/count/replace mit ReDoS-Schutz und Timeout), SHA-256/CRC32-Hash, Sortierliste/Median, Code-Sandbox mit AST-Allowlist, Ressourcenlimits, Namespace-Isolation (`unshare`: read-only Root, kein Netz, eigener PID-Namespace, 8-MiB-tmpfs `/tmp`) und Seccomp-BPF-Filter (127 gesperrte Syscall-Namen inkl. Datei-Metadaten, Schreibflags bei `open`/`openat`, `EPERM`; Lesen erlaubt; Fallback auf Prozess-Sandbox; harmloses `print` wird in einen begrenzten Puffer abgefangen); deterministischer Integrator.
- **Budget-Guard:** Tokens, Laufkosten, Tageskosten (`--max-daily-cost-usd`, Summe aus `attempts` je UTC-Tag), Zeit, Agenten, Schritte; Pause/Resume. Vor jedem Worker- und Planeraufruf werden Tokens und Worst-Case-Kosten inklusive Tagesrest reserviert, damit parallele Aufrufe das Limit nicht überschreiten.
- **Gedächtnis:** SQLite für Aufgaben, Teilschritte, Versuche, Ereignisse, Fehlermuster, Reflexionen, Lehren-Erfolgsbilanz, Wissen, Prompt-/Modellstatistiken, Experimente und Jobs. Lehren werden pro Fehlersignatur dedupliziert, nach gemessenem Nutzen mit 7-Tage-Halbwertszeit abgewertet, sortiert und bei wiederholtem Misserfolg pensioniert.
- **Optimierung:** UCB1-Promptwahl, beobachtungsbasierter Modell-Router, isolierte Policy-Evolution mit konservativem Gate.

Details: [ARCHITECTURE.md](ARCHITECTURE.md).

## Gemessene Ergebnisse (Offline-Referenzbackend)

> Die echte LLM-Messung steht getrennt in [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md). Die folgenden Zahlen nutzen ausschließlich das Offline-Referenzbackend.

Test-Split, 80 Aufgaben, 3 Wiederholungen, Seed `20261218`; vollständige Tabellen und Grenzen in [BENCHMARKS.md](BENCHMARKS.md):

| System | Erfolg | Tokens/Aufgabe | Latenz Median (ms) | Fehlerquote |
|---|---:|---:|---:|---:|
| Einzelagent (`single`) | 65,0 % | 76,47 | 0,03 | 35,0 % |
| AgentLab initial (`agentlab_v0`) | 100,0 % | 306,03 | 1,22 | 0,0 % |
| AgentLab evolviert (`agentlab`) | 100,0 % | 226,06 | 1,21 | 0,0 % |

- Der Einzelagent scheitert nur an den 28 mehrteiligen Aufgaben; skalare und Code-Aufgaben löst er vollständig.
- AgentLab benötigt Faktor 2,96 Tokens pro Aufgabe, aber nur Faktor 1,92 pro erfolgreicher Lösung (226,06 vs. 117,65).
- Iteration 15: Korpus auf 100 Aufgaben erweitert (80 Test), drei neue Verifier (Einheiten, Datum, Prozent), Tageskostenlimit, Lehren-Abwertung/Multi-Seed. Multi-Seed über 5 Seeds: `agentlab` 226,06 ± 0,00 Tokens; Details in [BENCHMARKS_MULTISEED.md](BENCHMARKS_MULTISEED.md).
- Iteration 2 (Prompt-Scoping) senkte die Tokens bei 32 Teilen von 14.787,5 auf 3.967,0 (−73,2 %) und bei `multi_part` um 23 %.
- Iteration 3 (Policy-Evolution mit gepaartem Gate, 3 Wiederholungen) senkte die Test-Tokens von 325,48 auf 301,90 (−7,2 %) bei gleicher Qualität; die Endpolicy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` war in 5/5 unabhängigen Evolutionsläufen identisch.
- Iteration 4 reserviert Tokens und Worst-Case-Kosten vor jedem Worker-Aufruf; parallele Worker überschreiten das Limit nicht mehr.
- Iteration 5: Plan-Reparatur rettete im simulierten Planerversagen 16/16 Testaufgaben (0 % → 100 %); Lehren-Pensionierung senkte den Lehren-Prompt-Anteil im kontrollierten Experiment von 68 auf 35 Tokens; auch der LLM-Planer reserviert Budget vor dem Aufruf; 95-%--Bootstrap-Konfidenzintervalle zeigen die Unsicherheit (z. B. `agentlab` Tokens/Aufgabe 239,8–361,6, `single` Erfolg 30–70 %).
- Iteration 7 (R-02): Die Code-Sandbox läuft standardmäßig in unprivilegierten Namespaces (read-only Root, kein Netz, eigener PID-Namespace, 8-MiB-tmpfs `/tmp`) mit automatischem Fallback auf die Prozess-Sandbox. Der Median-Overhead je Code-Prüfung stieg von 75,36 auf 95,36 ms (+20,00 ms); Erfolg, Qualität und Tokens des Offline-Benchmarks blieben für `single`, `agentlab` und `agentlab_serial` unverändert (Latenz `agentlab` 24,91 ms Mittel / 7,36 ms Median, u. a. durch Sandbox-Overhead und VM-Schwankung).
- Iteration 8 (E-23): Die Code-Sandbox erlaubt harmlose `print`-Aufrufe, fängt die Ausgabe aber in einem Puffer von höchstens 4096 Zeichen ab (kein stdout/stderr, `file=` abgelehnt). T-C3 mit Demo-`print` besteht 4/4. Der erneute echte Modelllauf auf T-C3 (`benchmarks/results/t_c3_recheck.json`) endet ohne Sandbox-Fehler bei 3/4 Checks (`single`) bzw. 1/4 Checks (`agentlab`); die restlichen Fehler sind Logikfehler des Modells.
- Iteration 9 (R-02): Die Namespace-Sandbox erhielt einen Seccomp-BPF-Filter (x86_64: 249 Befehle, 117 gesperrte Syscall-Namen und Schreibflags bei `open`/`openat`, `EPERM`). Median-Overhead +13,16 ms (62,60 → 75,76 ms, Faktor 1,210); Rohdaten archiviert als `sandbox_overhead_iteration9.json`.
- Iteration 10 (R-02 Review): Der Filter blockiert jetzt auch Datei-Metadaten-Syscalls (`setxattr`-Familie, `fchmodat2`, x86_64 `utime`/`utimes`/`futimesat`) → x86_64: 269 Befehle, 127 gesperrte Namen + `open`/`openat`-Prüfung; aarch64: 225 Befehle, 108 + `openat` (ungetestet). Median-Overhead je Code-Prüfung +7,34 ms (67,40 → 74,74 ms, Faktor 1,109), `strict` 75,03 ms; Kompatibilität 1/1 in `off`/`auto`/`strict`, 141/141 Tests. Der Offline-Benchmark mit aktiver Namespace+Seccomp-Sandbox (240 Records) bestätigt Erfolg, Qualität und Tokens der festen Policy (301,90 Tokens/Aufgabe); `agentlab_v0` 393,52 Tokens (UCB-Schwankung); Latenz `agentlab` 18,31 ms Mittel / 3,65 ms Median, Code 79,83 ms (VM-abhängig). AppArmor, cgroups und Container sind auf der VM nicht verfügbar; Details in [ARCHITECTURE.md](ARCHITECTURE.md), [BENCHMARKS.md](BENCHMARKS.md) und `benchmarks/results/sandbox_overhead.json`.
- Iteration 11 (R-08 Multi-Prozess-Queue): `queue work` übernimmt Jobs per Lease (`claim_next_job`, `lease_owner`/`lease_expires_at`/`attempts`), hält sie per Heartbeat aktiv, reklamiert abgelaufene Leases nach Crash (`SIGKILL`) und weist veraltete Schreiber ab. `queue add`/Resume-Jobs sind für aktive Duplikate idempotent; `run`-Jobs nutzen die deterministische Task-ID `job_<id>` und legen bei Replay keine zweite Aufgabe an. Nachweis: 4 Prozesse/40 Jobs (jeder genau einmal), SIGKILL-Recovery (`attempts=2`), 2 Worker/12 Jobs ohne Duplikate, 147/147 Tests; Messung `benchmarks/results/iteration11_multiprocess.json` (0 Doppelausführungen; bei kurzen Offline-Jobs kein Durchsatzgewinn durch mehr Worker: 87,03/88,41/110,45 ms für 1/2/4 Worker). Offline-Benchmark unverändert (301,9 Tokens/Aufgabe). Details in [ARCHITECTURE.md](ARCHITECTURE.md), [PROGRESS.md](PROGRESS.md), [EXPERIMENTS.md](EXPERIMENTS.md).
- Latenzwerte sind maschinenabhängig und schwanken auf der geteilten VM; Tokens, Aufrufzahlen, Erfolgsquote und Qualität sind stabil.
- **Wichtig:** Das Offline-Backend ist ein begrenztes Referenzmodell. Der Benchmark misst Orchestrierungsmechanik, nicht die Überlegenheit von Multi-Agenten mit Frontier-LLMs.

## Tests

```bash
python3 -m unittest discover -s tests
# 193 Projekttests, ca. 10 s, alle bestanden
```

Abgedeckt: Werkzeuge/Sandbox inkl. Namespace-Isolation, Seccomp-BPF-Filter, Fallback, abgefangenem `print` und Marker-Schutz, Planung und LLM-Planvalidierung, Einheiten-/Datums-/Prozent-Verifier, Plan-Reparatur, Store/Gedächtnis inkl. Lehren-Deduplizierung, Abwertung und Nutzungsgewichtung, Tageskostenlimit, Token-Kalibrierung, Engine inkl. Retry/Reflexion/Exploration/Pause/Resume/Crash-Recovery/Budgetreservierung, Planer-Budgetreservierung, Router/Prompt-UCB/HTTP-Adapter/Kostenschranke, isolierte Evolution mit gepaartem Gate, Bootstrap-Konfidenzintervalle, Multi-Seed-Aggregation, Rubric-Grading, Freitextaufgaben, Nur-Online-Modus und Online-Bericht, CLI, Sicherheits- und Lasttests.

## Projektgedächtnis und Berichte

- [MISSION.md](MISSION.md) — Auftrag, Prinzipien, Anforderungsabdeckung, Erfolgskriterien
- [ARCHITECTURE.md](ARCHITECTURE.md) — Architektur, Datenfluss, Sicherheitsgrenzen, Alternativen
- [PROGRESS.md](PROGRESS.md) — Iterationsprotokoll, Prüfstand, Wiederaufnahme
- [EXPERIMENTS.md](EXPERIMENTS.md) — Hypothesen, Experimente, Ablationen, negative Ergebnisse
- [BENCHMARKS.md](BENCHMARKS.md) — automatisch erzeugter Offline-Benchmark-Bericht
- [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md) — automatisch erzeugter Bericht der echten lokalen LLM-Evaluation
- [BENCHMARKS_MULTISEED.md](BENCHMARKS_MULTISEED.md) — Varianzbericht über 5 Seeds
- [KNOWLEDGE.md](KNOWLEDGE.md) — Literaturanalyse mit Quellen, eigene Erkenntnisse, offene Fragen
- [ERRORS.md](ERRORS.md) — tatsächliche Fehler, Ursachen, Behebungen, bekannte Risiken
- [ROADMAP.md](ROADMAP.md) — priorisierte nächste Schritte mit Akzeptanzkriterien
- [examples/README.md](examples/README.md) — drei lauffähige Beispiele mit erwarteter Ausgabe
- [IDEAS_100.md](IDEAS_100.md) — 100 konkrete Ausbauideen mit Status, Metrik und Batch-Regeln
- [IDEAS_100_NEXT.md](IDEAS_100_NEXT.md) — 100 weitere Verbesserungsideen (N-01 bis N-100)
- [REPORT.md](REPORT.md) — vollständiger Abschlussbericht
- [SOURCE_CODE.md](SOURCE_CODE.md) — vollständige Quellcode-Anlage (automatisch erzeugt)

Rohdaten: [benchmarks/results/benchmark.json](benchmarks/results/benchmark.json), [benchmarks/results/benchmark_multiseed.json](benchmarks/results/benchmark_multiseed.json), [benchmarks/results/benchmark_online.json](benchmarks/results/benchmark_online.json), [benchmarks/results/t_c3_recheck.json](benchmarks/results/t_c3_recheck.json), [benchmarks/results/iteration15_lessons_transfer.json](benchmarks/results/iteration15_lessons_transfer.json), [benchmarks/results/token_calibration.json](benchmarks/results/token_calibration.json), [benchmarks/results/sandbox_overhead.json](benchmarks/results/sandbox_overhead.json) (Iteration 10), `benchmarks/results/iteration11_multiprocess.json` (Iteration 11), archivierte Sandbox-Messungen `sandbox_overhead_iteration9.json` und `sandbox_overhead_iteration7.json`, archivierte Iterationen `benchmark_iteration1.json` bis `benchmark_iteration4.json`, Iterations-5-Experimente `iteration5_experiments.json` und Stabilitätsläufe `evolution_stability*.json` unter `benchmarks/results/`.

## Grenzen

- Die Online-Messung nutzt ein kleines quantisiertes CPU-Modell (`Qwen2.5-1.5B-Instruct`, Q4_K_M), 30 Aufgaben und eine greedy Wiederholung; die Konfidenzintervalle überlappen, Aussagen sind nicht statistisch signifikant. Kein gehostetes oder Frontier-Modell getestet.
- AgentLab war auf Freitext schlechter als der Einzelagent (70 % vs. 80 %); der LLM-Planer zerlegte einfache Aufgaben teils falsch oder zu fein, und `escalate_general` kann wegen des Nicht-Leer-Verifiers falsche Antworten als verifiziert markieren.
- Code-Sandbox nutzt standardmäßig Namespace-Isolation (read-only Root, kein Netz, eigener PID-Namespace, 8-MiB-tmpfs `/tmp`) plus Seccomp-BPF-Filter (`EPERM` für Netzwerk, Fork/Exec, Datei-Schreiben und -Metadaten u. a.; Lesen erlaubt). Sie ist kein Container: kein AppArmor, keine cgroups, keine Kernel-Härtung; alle Dateien bleiben lesbar, Host-Speicher/CPU/PIDs haben kein cgroup-Limit, und ohne Namespaces/Seccomp greift die Prozess-Sandbox ohne Filter. Nicht für feindlichen Code ohne zusätzliche Härtung geeignet. `print` ist erlaubt, wird aber in einen Puffer von höchstens 4096 Zeichen abgefangen und schreibt nie auf stdout/stderr oder in Dateien. Beim T-C3-Recheck mit echtem Modell scheiterten die Lösungen weiterhin an eigenen Logikfehlern (3/4 bzw. 1/4 Checks).
- `general`-Aufgaben haben keinen deterministischen Qualitätsprüfer (nur Nicht-Leer-Prüfung); externe Rubrics bewerten Freitext separat.
- Kleine Stichproben (offline 80 Testaufgaben, 3 Wiederholungen; online historisch 30 Aufgaben, 1 Wiederholung); keine Signifikanzaussage. Der Lehren-Transfertest (Iteration 15) nutzt ein simuliertes Modell, kein echtes LLM; die Token-Kalibrierung meldet für den historischen Online-JSON `insufficient_data`, weil Zeichenlängen fehlen. Tageskostenlimit und Verifier sind getestet, nicht mit einem echten LLM-Langzeitlauf gemessen.
- Multi-Prozess-Queue nur auf einem Host mit lokaler SQLite-Datei und kurzen Offline-Jobs getestet; keine verteilten Hosts, kein Netzwerk-Dateisystem, kein echtes LLM unter paralleler Last. Mehr Worker brachten bei 16 kurzen Offline-Jobs keinen Durchsatzgewinn (1/2/4 Worker: 87,03/88,41/110,45 ms); belegt ist die Korrektheitsgarantie (0 Doppelausführungen).
- Policy-Evolution optimiert Policy-Daten, nicht beliebigen Quellcode; der Gate ist durch gepaarte Mehrfachmessung stabilisiert, Latenz bleibt aber maschinenabhängig.
- Lehren-Gewichtung ist mit kontrolliertem Speicherexperiment belegt, nicht mit kontrolliertem LLM-Experiment; Plan-Reparatur wurde online beobachtet (28-mal `escalate_general`), aber nicht isoliert gemessen.
- Tokenzahlen des Offline-Backends sind Schätzungen aus Zeichenlängen; online sind es echte Usage-Werte. Bootstrap-Intervalle zeigen die Unsicherheit der kleinen Stichprobe, ersetzen aber keine Signifikanztests.
