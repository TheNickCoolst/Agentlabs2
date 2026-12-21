# AgentLab — Abschlussbericht

**Version:** 0.1.0  
**Datum:** 21. Dezember 2026  
**Arbeitsstand:** Branch `main`, Iteration 46  
**Quellcode-Anlage:** [SOURCE_CODE.md](SOURCE_CODE.md) (vollständig, automatisch erzeugt, mit SHA-256-Prüfsummen)

---

## 1. Executive Summary

AgentLab ist ein lauffähiges Multi-Agenten-System in Python, das Aufgaben zerlegt, dynamisch spezialisierte Agenten erzeugt, mehrere Lösungswege prüft, Fehler mit Verifier-Feedback behebt, Erfahrungen dauerhaft in SQLite speichert und seine Policy in isolierten Subprozessen anhand reproduzierbarer Benchmarks verbessert. Es benötigt nur die Python-Standardbibliothek (≥ 3.10) und nutzt standardmäßig ein kostenloses, lokales, deterministisches Offline-Referenzmodell.

**Gemessene Ergebnisse (Test-Split, 20 Aufgaben, 3 Wiederholungen, Seed 20261218, Offline-Backend):**

- **Erfolgsquote:** AgentLab **100,0 %** (60/60 Läufe) gegenüber Einzelagent **50,0 %** (30/60). Der Einzelagent scheitert ausschließlich an den 10 mehrteiligen Aufgaben.
- **Ressourcen:** 301,90 Tokens/Aufgabe (geschätzt) gegenüber 95,25 beim Einzelagenten (Faktor 3,17), aber nur 301,90 gegenüber 190,50 Tokens pro erfolgreicher Lösung (Faktor 1,58). Kosten: 0 USD.
- **Selbstoptimierung:** Isolierte Policy-Evolution mit gepaartem Gate senkte die Dev-Tokens in zwei angenommenen Schritten: 373,38 → 301,25 (−19,3 %) → 280,12 (−7,0 %, zusammen −25,0 %) bei Qualität 1,0. Auf dem Test-Split sanken die Tokens von 392,68 (Initial-Policy) auf 301,90 (−23,1 %); die Endpolicy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` war in 5/5 unabhängigen Evolutionsläufen identisch.
- **Iteration 2 (Prompt-Scoping):** −23,0 % Tokens bei `multi_part` (581,77 → 448,17) und −73,2 % bei 32 Teilen (14.787,5 → 3.967,0) bei unveränderter Erfolgsquote.
- **Iteration 3 (Gate, Lehren):** Gepaarte Baseline/Kandidat-Messung mit 3 Wiederholungen; Tokens 325,48 → 301,90 (−7,2 %) gegenüber Iteration 2. Lehren werden pro Fehlersignatur dedupliziert.
- **Iteration 4 (Budgets):** Tokens und Worst-Case-Kosten werden vor jedem Worker-Aufruf reserviert; parallele Worker können das Limit nicht mehr überschreiten (Tests mit 1500-Token- und 0,50-USD-Limit).
- **Iteration 5 (Replanung, Gedächtnis, Statistik):** Deterministische Plan-Reparatur rettete im simulierten Planerversagen 16/16 Testaufgaben (0 % → 100 % Erfolg) mit einem zusätzlichen fehlgeschlagenen Aufruf pro Aufgabe. Nutzungsgewichtete Lehren pensionierten eine schädliche Lehre (Lehren-Tokens 68 → 35). Auch der LLM-Planer reserviert Budget vor dem Aufruf. 95-%-Bootstrap-Konfidenzintervalle: `agentlab` Tokens/Aufgabe 239,8–361,6, `single` Erfolgsquote 30,0–70,0 %.
- **Iteration 6 (echtes lokales LLM, R-01):** Evaluation mit `Qwen2.5-1.5B-Instruct` (Q4_K_M) über `llama-server` b13435, CPU, auf 30 Aufgaben (20 Korpus-Test + 10 neue Freitextaufgaben mit deterministischen Rubrics), Temperatur 0,0, Seed `20261218`, 1 Wiederholung. `agentlab`: 43,3 % Erfolg, Qualität 0,517, 1.387,2 echte Tokens/Aufgabe, 17,22 s Wanduhr, 13,3 % Fehlerquote, 0 USD; `single`: 36,7 %, 0,378, 284,2 Tokens, 2,57 s, 0 % Fehler. Also +6,7 Prozentpunkte Erfolg, +0,139 Qualität, aber 4,88× Tokens und 6,70× Wanduhrzeit; auf Freitext war AgentLab schlechter (70 % vs. 80 %); die 95-%-Konfidenzintervalle überlappen. Details: [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md), Rohdaten `benchmarks/results/benchmark_online.json`.
- **Iteration 7 (gehärtete Sandbox, R-02):** Die Code-Sandbox läuft standardmäßig in unprivilegierten User-, Mount-, Netz- und PID-Namespaces (`unshare --user --mount --net --pid --fork --map-root-user`): Root read-only (`EROFS`), kein Netz (`ENETUNREACH`), `/tmp` als 8-MiB-tmpfs, eigener PID-Namespace; automatischer Fallback auf die Prozess-Sandbox, `strict` verweigert Ausführung ohne Namespaces, `off` deaktiviert sie. Median-Overhead je Code-Prüfung +20,00 ms (75,36 → 95,36 ms, Faktor 1,265). Der Offline-Benchmark blieb bei Erfolg, Qualität und Tokens für `single`, `agentlab` und `agentlab_serial` identisch zu Iteration 5 (Latenz `agentlab` 24,91 ms Mittel / 7,36 ms Median). Rohdaten: `benchmarks/results/sandbox_overhead_iteration7.json` (archiviert).
- **Iteration 8 (`print`-Regel, E-23):** `print` in Modellcode ist erlaubt, wird aber von der Harness in einem Puffer von höchstens 4096 Zeichen abgefangen (kein stdout/stderr, `file=` abgelehnt, keine Dateischreibzugriffe, keine gefälschten Harness-Marker). T-C3 mit Demo-`print` besteht 4/4; der erneute echte Modelllauf (`benchmarks/results/t_c3_recheck.json`) endet ohne Sandbox-Fehler bei 3/4 Checks (`single`, Qualität 0,75, 392 Tokens) und 1/4 Checks (`agentlab`, Qualität 0,25, 1.738 Tokens, 4 Aufrufe, 1 `escalate_general`). Die Restfehler sind Modelllogik.
- **Iteration 9 (Seccomp-BPF, R-02):** Die Namespace-Sandbox installiert vor dem eigenen Code per `prctl` einen Seccomp-BPF-Filter (x86_64: 249 Befehle, 117 gesperrte Syscall-Namen plus Schreibflag-Prüfung für `open`/`openat`; `EPERM`; aarch64-Tabelle vorhanden, ungetestet). Blockiert sind u. a. Sockets, Prozessstart/`exec`, `ptrace`, Namespaces/Mount, Kernel-Funktionen, Dateiänderungen, Signale, IPC und `openat2`; Lesen bleibt erlaubt. `auto`/`strict` verlangen Namespace+Seccomp; sonst greift die Prozess-Sandbox (ohne Filter), `strict` verweigert. Messung: Median 62,60 ms (Prozess) vs. 75,76 ms (Namespace+Seccomp), +13,16 ms (Faktor 1,210), `strict` 72,66 ms; Kompatibilität 1/1 in allen Modi; Escape-Probe: `Seccomp: 2`, `Seccomp_filters: 1`, `EPERM` für Socket/Fork/Exec/Schreiben, Lesen erlaubt. AppArmor (kein Parser, Profil `unconfined`), cgroups (delegiertes Verzeichnis nicht schreibbar, cgroup2-Mount verweigert) und Container (keine Werkzeuge) sind auf der VM nicht nutzbar. Rohdaten: `benchmarks/results/sandbox_overhead_iteration9.json` (archiviert; Iteration 7: `sandbox_overhead_iteration7.json`).
- **Iteration 10 (Review Seccomp, Offline-Benchmark mit Sandbox, R-02):** Ein Review fand eine Filterlücke: `fchmodat2`, die xattr-Familie und x86_64 `utime`/`utimes`/`futimesat` wurden nicht per Seccomp blockiert, sondern nur durch den read-only Mount (`EROFS`, 30); die Deny-Liste wurde um 10 Namen (x86_64) bzw. 7 (aarch64) ergänzt (E-24). Stand: x86_64 269 BPF-Befehle, 127 gesperrte Syscall-Namen + `open`/`openat`-Prüfung; aarch64 225 Befehle, 108 + `openat` (ungetestet); Syscall-Nummern gegen Header abgeglichen. Tests prüfen zusätzlich `O_RDONLY|O_TRUNC`, `openat` `O_RDWR`, `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2`, `utime` → `EPERM`; 141/141 Tests. Messung Iteration 10: Median 67,40 ms (Prozess) vs. 74,74 ms (Namespace+Seccomp), +7,34 ms (Faktor 1,109), `strict` 75,03 ms; Kompatibilität 1/1. Offline-Benchmark mit aktiver Namespace+Seccomp-Sandbox (240 Records, `benchmarks/results/benchmark.json`): Erfolg, Qualität und Tokens der festen Policy unverändert (95,25 / 301,90 / 301,90); `agentlab_v0` 393,52 statt 392,35 (UCB-Schwankung); Latenz `agentlab` 18,31 ms Mittel / 3,65 ms Median, Code 79,83 ms (VM-abhängig). Details: [BENCHMARKS.md](BENCHMARKS.md), `benchmarks/results/sandbox_overhead.json`.
- **Iteration 11 (Multi-Prozess-Queue, R-08):** `jobs` speichert `lease_owner`, `lease_expires_at`, `attempts`; `claim_next_job` übernimmt atomar per `BEGIN IMMEDIATE`, `heartbeat_job` verlängert die Lease, `recover_expired_jobs` reklamiert abgelaufene Jobs, `update_job(..., owner=...)` fängt veraltete Schreiber ab, und `enqueue_job(..., dedupe=True)` dedupliziert aktive Jobs. `queue work` hält die Lease per Hintergrund-Heartbeat und nutzt die deterministische Task-ID `job_<id>`, damit ein Replay nach Crash keine zweite Aufgabe anlegt. Nachweis: 4 Prozesse/40 Jobs (jeder genau einmal), SIGKILL-Recovery (`attempts=2`, veralteter Schreibversuch abgelehnt), 2 Worker/12 Jobs ohne Duplikate, Replay 1 Aufgabe statt 2; 147/147 Tests (8,080 s). Messung `benchmarks/results/iteration11_multiprocess.json`: 16 Offline-Jobs, 0 doppelte Aufgaben; 1/2/4 Worker 87,03/88,41/110,45 ms (kein Durchsatzgewinn bei kurzen Offline-Jobs, Start-/SQLite-Overhead dominiert); Offline-Benchmark unverändert (301,9 Tokens/Aufgabe). Fehler E-25 (Deduplizierung kollidierte mit automatischer Wieder-Einreihung) wurde gefunden und behoben.
- **Iteration 12 (100 Ideen, Batch 1):** [IDEAS_100.md](IDEAS_100.md) listet 100 konkrete Ausbauideen mit Metriken. Batch 1 setzt davon sechs um: `doctor` (Python, Home, DB-`quick_check`, Offline-Backend, Policy, Queue-Leases, Sandbox), `backup` (SQLite-Online-Backup), `queue stats` (Zähler/Versuche/abgelaufene Leases), `queue retry`/`cancel` mit validierten Statusübergängen, `attempts` in `queue list` sowie `knowledge export`/`import` als versioniertes JSON mit Validierung. Drei neue CLI-Tests; 150/150 Tests (9,084 s). Fehler E-26 (Tippfehler in neuer Ausgabe) wurde beim Testen gefunden und behoben.
- **Iteration 13 (100-Ideen-Batch 2):** `version`/`--version`, Lease-Heartbeat mit Jitter, `queue list --status/--kind`, Schema-Version (`meta.schema_version=1`) mit Alt-DB-Migration und Ablehnung neuerer Schemata, Ground-Truth-Test (28/28 Korpusaufgaben gelöst) und Latenz-Perzentile p50/p90/p95 in `summarize_records` und im Markdown-Bericht. Vier neue Testmethoden; 154/154 Tests (10,506 s).
- **Iteration 14 (100-Ideen-Batch 3):** `benchmark --compare alt.json` markiert Regressionen (Exit 1), Freitext-Korpus auf 20 Aufgaben erweitert (`FT-11` bis `FT-20`), `queue purge` mit Status/Zeitfenster und Dry-Run, kooperativer Abbruch laufender Jobs über `cancel_requested` inklusive Alt-DB-Migration, Lückenmarkierung `partN=UNVERIFIED` im Integrator. Sechs neue Testmethoden; 160/160 Tests (8,253 s).
- **Iteration 15 (100-Ideen-Batch 4):** Einheiten-, Datums- und Prozent-Verifier (I-36/37/38), Tageskostenlimit aus `attempts` je UTC-Tag (I-73), Token-Kalibrierung mit ehrlichem `insufficient_data` auf dem historischen Online-JSON (I-75), Korpus auf 100 Aufgaben (20 Dev/80 Test) mit 72 neuen Ground-Truth-Aufgaben (I-86), Multi-Seed-Benchmark über 5 Seeds (I-87), Lehren-Abwertung mit 7-Tage-Halbwertszeit (I-58) und simulierter Lehren-Transfertest (I-59: 0 % → 100 % Erfolg, 229 → 129 Tokens, −43,67 %). Neuer Offline-Benchmark (80 Testaufgaben, 3 Wiederholungen): `single` 65,0 % / 76,47 Tokens, `agentlab_v0` 100 % / 306,03, `agentlab` 100 % / 226,06. 13 neue Testmethoden; 173/173 Projekttests (9,524 s). Der Transfertest nutzt ein simuliertes Modell, kein echtes LLM.
- **Iteration 16 (neue 100-Ideen-Liste, Batch 1):** `IDEAS_100_NEXT.md` listet 100 weitere Verbesserungsideen (N-01 bis N-100). Batch 1 setzt acht um: `status --status/--search`, `trace --event-type/--subtask`, `usage [--days N]`, `queue list --sort`, `queue add --goal-file`, `knowledge list --min-confidence`. Zwei neue Testmethoden; 175/175 Projekttests (lokal inkl. nicht versionierter Harness-Tests 211/211, 3 übersprungen).
- **Iteration 17 (Batch 6, N-09 und N-11 bis N-17):** Rollenfilter `memory models --role`, `queue work --idle-sleep/--idle-timeout` (kein Busy-Loop), `queue list --has-error/--label/--verbose` (Lease-Status), `queue retry --all-failed [--dry-run]`, `queue cancel --all-queued`, Job-Labels in Anlage/Liste/Statistik, `queue stats --by-day` und `by_label`; `jobs.label` mit Schema-Version 2 und Alt-DB-Migration. Drei neue Testmethoden; 178/178 Projekttests (lokal inkl. Harness-Tests 214/214, 3 übersprungen).
- **Iteration 18 (Batch 7, N-10, N-18 bis N-20, N-30):** Globales `--yes` mit Bestätigung für destruktive Queue-Befehle und `db vacuum`; `queue purge --dry-run --json`; `agentlab db vacuum` (Größe vor/nach, Integrität); `agentlab db export|import <json>` mit Roundtrip-Test; kompaktes einzeiliges Retry-Feedback (160 Zeichen). Zwei neue Testmethoden; 180/180 Projekttests (lokal inkl. Harness-Tests 216/216, 3 übersprungen). `SOURCE_CODE.md` in diesem Batch bewusst nicht neu erzeugt.
- **Iteration 19 (Batch 8, N-21 bis N-23, N-29):** Statistik-Verifier (Populations-Varianz, Standardabweichung, Perzentile p0..p100 mit linearer Interpolation), CSV-Tabellen-Verifier ohne Zusatzpakete (`rows`, `columns`, `sum(spalte)`, `count(spalte>wert)`), Regex-Verifier (find/count/replace) mit Längenlimits, statischer ReDoS-Prüfung und hartem 0,5-s-Timeout im Kindprozess; `agentlab verify` für Einzelchecks per CLI mit Exit 0/1. Sechs neue Testmethoden; 186/186 Projekttests (lokal inkl. Harness-Tests 222/222, 3 übersprungen). `SOURCE_CODE.md` wieder nicht neu erzeugt.
- **Iteration 20 (Batch 9, N-24 bis N-28):** Block C vollständig: Einheiten mit Präfixen (`µs/ms`, `B/KB/MB/GB/TB`, Zeitumrechnung), Zeitzonen-Offsetdifferenz aus ISO-Datetimes (Sommer/Winter), Zinseszins `(compound)`, SHA-256/CRC32-Verifier mit bekannten Testvektoren, Sortier-/Median-Verifier mit Duplikaten und negativen Zahlen; `verify`-CLI und Offline-Backend decken alle neuen Kinds ab. Randfälle für Statistik/CSV (leere Liste, fehlende Datenzeile, Einzelelement) getestet und dokumentiert. Sieben neue Testmethoden; 193/193 Projekttests (lokal inkl. Harness-Tests 229/229, 3 übersprungen). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 21 (Batch 10, N-31, N-32, N-33, N-36):** `memory lessons --sort decayed|raw` zeigt dieselbe Reihenfolge wie der Store (abgewertet oder roh); `memory export|import <json>` sichert Fehlermuster und Lehren als versioniertes Snapshot, validiert das Format atomar und ist beim doppelten Import idempotent (Duplikate werden übersprungen); das Lehren-Budget begrenzt alle injizierten Lehren im Prompt hart auf 500 Zeichen, sowohl direkt in `build_user_prompt` als auch über den Worker. `SECRET_PATTERNS` in `slop_guard.py` heißt jetzt `HARDCODED_LITERAL_PATTERNS` (CodeQL-Fehlalarm vermeiden). Vier neue Testmethoden; 197/197 Projekttests (lokal inkl. Harness-Tests 233/233, 3 übersprungen). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 22 (Batch 11, N-34, N-35, N-37, N-38, N-39, N-40):** Block D vollständig: Wissens-Tags (`--tag`, Filter, Export/Import), Konfliktliste bei abweichendem Inhalt je `kind:key`, lexikalische Lehrensuche mit Bonus im Store und Worker (`--query`), Episoden-Zusammenfassungen hart auf 300 Zeichen begrenzt, Reparaturstrategie-Statistik (`memory repairs`) und Wissens-Löschung mit Grund im Event- und Audit-Protokoll (`knowledge delete --reason`, `knowledge audit`); Schema-Version 3 mit Tags-Migration. Vier neue Testmethoden; 201/201 Projekttests (lokal inkl. Harness-Tests 237/237, 3 übersprungen). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 23 (Batch 12, N-41, N-42, N-48, N-49):** `usage --cost-per-day` zeigt den Tagesverlauf als ASCII-Tabelle mit denselben Werten wie `usage --json`; `RunGuard.budget_warning()` löst einmalig ab 80 % eines Limits das Event `budget_warning` aus, ohne den Task abzubrechen (Duplikatschutz über `Store.has_event`); Timeout-Fehler nennen Limit und vergangene Zeit (`timeout_message`, `OperationTimeout` bei Regex, `ModelError` bei Modellaufrufen); `RetryBackoff` wartet deterministisch exponentiell bei wiederholbaren Backend-Fehlern und ist mit injizierbarer Uhr/Schlaffunktion testbar. Sieben neue Testmethoden; 208/208 Projekttests (lokal inkl. Harness-Tests 244/244, 3 übersprungen; 11,5 s). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 24 (Batch 13, N-43 bis N-47, N-50):** Block E vollständig: Modell-Fallback-Kette versucht auch nach nicht-wiederholbaren Fehlern das nächste Profil; `models check` prüft jedes Profil mit Latenz und fängt Fehler; Preisprofile `AGENTLAB_PRICE_PROFILES`/`AGENTLAB_PRICE_PROFILE` steuern die Kostenschranke; `attempts` protokollieren `estimator_version` sowie Prompt-/Completion-Zeichenlängen (Schema-Version 4 mit Migration, Altzeilen als `legacy-v0`), Online-Records enthalten Zeichenlängen und `calibrate_tokens.py` meldet `status: ok`; `memory models` zeigt deterministische Bootstrap-Intervalle (`ci95_low`/`ci95_high`). Vier neue Testmethoden plus erweiterte Tests; 212/212 Projekttests (lokal inkl. Harness-Tests 248/248, 3 übersprungen; 12,4 s). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 25 (Batch 14, N-51, N-52, N-55, N-56, N-57):** `benchmark --only <ids>` führt exakt die genannten Aufgaben aus; `summarize_records` liefert getrennte 95-%-Bootstrap-CIs je Kategorie und `BENCHMARKS.md` zeigt die CI-Überlappung zwischen Systemen; `--task-timeout`/`--total-timeout` brechen hängende Aufgaben als `timeout` in unter 2 s ab; `--jsonl <pfad>` schreibt einen gültigen JSON-Record je Zeile; der Freitext-Leakage-Check markiert erwartete Antworten, die schon in der Aufgabenstellung stehen (`meta.leakage` im Online-Bericht). Fünf neue Testmethoden; 217/217 Projekttests (lokal inkl. Harness-Tests 253/253, 3 übersprungen). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 26 (Batch 15, N-53, N-54, N-58, N-59, N-60):** Block F vollständig: paarweiser Sign-Flip-Permutationstest mit deterministischem Seed und Bonferroni-Hinweis (`permutation_tests` im Ergebnis, CLI und `BENCHMARKS.md`); `--seeds` plus `--repeats` zählt alle Läufe im Varianzbericht (`total_runs`, `runs` je System und Seed); Online-Kostenabweichung aus Tokens × konfigurierten Preisen gegen gemessene Kosten in Prozent (`meta.cost_checks`, Online-Bericht), `SingleAgentRunner` berechnet Kosten und bezahlte Online-Läufe erhalten ein Kostenbudget; Reproduzierbarkeitsmanifest (`scripts/reproduce_check.py --write`/Check mit Exit 1 bei Code-, Korpus- oder Ergebnis-Abweichung); validiertes Experiment-Archiv (`agentlab/experiments.py`, Pflichtfelder Hypothese/Änderung/Metrikt/Wert, Schema-Prüfung). Sieben neue Testmethoden plus erweiterter CLI-Test; 224/224 Projekttests (lokal inkl. Harness-Tests 260/260, 3 übersprungen; 12,7 s). `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 27 (Batch 16, N-61, N-62, N-67, N-68, N-69, N-70):** Sicherheit und Robustheit Teil 1: Pfadprüfung gegen `..`-Traversal und Verlassen eines erlaubten Wurzelverzeichnisses für Export/Import/Backup; Secret-Maskierung (`agentlab/redact.py`) für Bearer-Token, `sk-...` und `api_key=` in `ModelError` und CLI-Fehlern; hartes Wissens-Content-Limit von 6000 Zeichen mit Ablehnung beim Import (atomare Vorprüfung); JSON-Importgrößenlimit von 1.000.000 Bytes mit Abbruch vor dem Parsen; `AGENTLAB_SQLITE_BUSY_TIMEOUT_MS` (0–600000, Standard 30000) mit Ablehnung ungültiger Werte; Backup prüft das Ziel per `PRAGMA quick_check` und besteht den Test während einer offenen Schreibtransaktion. Fünf neue Testmethoden in `tests/test_security_limits.py`; 229/229 Projekttests (lokal inkl. Harness-Tests 265/265, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 28 (Batch 17, N-63, N-64, N-65, N-66):** Block G vollständig: Seccomp-Schreibmaske inklusive `O_TMPFILE`-Bit mit Escape-Probe (`EPERM`/blocked:1); Host-Pfad-Maskierung in Sandbox-Ausgaben (`<home>`, `<repo>`, `<tmp>`, `<cwd>` plus Regex); AST-Allowlist für Comprehensions (sichere List-/Set-/Dict-/Generator-Beispiele erlaubt, Walrus/Lambda/Yield/Async/Dunder-Exploits abgelehnt); `random` im Sandbox-Code erlaubt mit deterministischem Seed 0 und explizitem `random.seed(...)`, zwei Läufe identisch. Vier neue Testmethoden plus erweiterter Seccomp-Probe in `tests/test_security.py`; 233/233 Projekttests (lokal inkl. Harness-Tests 269/269, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 29 (Batch 18, N-71, N-72, N-73, N-76, N-77):** Block H Teil 1: `plan show <task_id>` als topologischer ASCII-DAG mit Status, Abhängigkeiten und `+-->`-Kanten (`--json` mit Topologie); `run --dry-run` liefert Plan, Plan-Hash, Arbeiter- und Aufrufschätzung sowie Token-Worst-Case ohne Modellaufruf und ohne Task-Persistenz; Plan-Hash (SHA-256) im Checkpoint, bei jedem Resume geprüft (manipuliertes oder fehlendes Plan-JSON wird abgelehnt, `sync_plan` aktualisiert den Hash); `retry_scheduled`-Event mit erwartet/erhalten im Trace; `retry_skipped` und sofortiger Stopp ohne Extra-Aufruf bei nicht-wiederholbaren Fehlern. Zehn neue Testmethoden; 243/243 Projekttests (lokal inkl. Harness-Tests 279/279, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 30 (Batch 19, N-74, N-75, N-78, N-79, N-80):** Block H komplett: Teilergebnis-Cache per Hash (nur verifizierte Ergebnisse, `cache_hit`-Events mit Tokenersparnis; Wiederholung benötigt 0 Modellaufrufe/0 Tokens); dynamische Parallelität (`--dynamic-parallel`, `ParallelismController`, Verkleinerung bei Fehlern/Langsamkeit, Erholung, `parallel_width`-Events, kontrollierter Vergleich statisch vs. dynamisch); Plan-Reparatur-Historie je Fehler-Signatur und Strategie mit Quote in `memory repairs` und `--by-signature --json`; Seed-Herkunft in jedem Attempt (`seed`, `seed_origin`) inklusive Planer und Repro-Nachweis mit identischem Seed; Task-Tags (`run --tag`, `status --tag` exakt, Anzeige in Text/JSON) mit Schema-Version 5 und Migrationen. Fünf neue Testmethoden plus erweiterte Store-/Replan-/CLI-Tests; 248/248 Projekttests (lokal inkl. Harness-Tests 284/284, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 31 (Batch 20, N-81, N-82, N-83, N-88, N-90):** Block I Teil 1: Property-Test mit 1000 Zufallsausdrücken gegen Python-/Fraction-Referenz ohne Abweichung; Planner-Fuzz mit Zufallstexten, zufälligen JSON-Payloads und tiefen/überlangen Nummerierungen (nur `PlanValidationError`/Erfolg, Absicherung gegen Riesenzahlen, Rekursionstiefe und Nicht-String-`kind`); Ressourcenprofil je Verifier (`verifier_profile` mit CPU/Peak-RSS in isolierten Kindprozessen für alle 14 Verifier-Kinds) im Benchmark-JSON; Doku-Linkprüfer `scripts/check_doc_links.py` mit Test für toten Link; Schema-Validator `validate_benchmark_result` für das Offline-Benchmark-JSON inklusive Test für fehlende/typfalsche Schlüssel. Sieben neue Testmethoden in `tests/test_fuzz_robustness.py`, `tests/test_docs_links.py` und `tests/test_benchmarks.py`; 255/255 Projekttests (lokal inkl. Harness-Tests 291/291, 3 übersprungen, 16,6 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 32 (Batch 21, N-84, N-85, N-86, N-87, N-89):** Block I komplett: `scripts/coverage_html.py` erzeugt eine trace-basierte HTML-Abdeckung ohne Zusatzpaket und markiert fehlende Zeilen; `Makefile` mit `make test` führt Unit-Tests und Smoke-Benchmark aus und gibt Exit-Codes korrekt weiter; `scripts/precommit_check.py` prüft Tests und die Struktur von `SOURCE_CODE.md`, ohne die Datei zu verändern, und blockiert absichtliche Fehler; `scripts/changelog.py` erzeugt deterministisches Markdown aus git-Commits; drei lauffähige Beispiele unter `examples/` mit erwarteten Ausgaben und Test. Sechs neue Testmethoden in fünf Testdateien; 261/261 Projekttests (lokal inkl. Harness-Tests 297/297, 3 übersprungen, 17,8 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 33 (Batch 22, N-91 bis N-95):** Block J Teil 1: `queue add --batch <jsonl|->` legt einen Job je eindeutigem Ziel an und dedupliziert aktive Duplikate; gespeicherte Prompt-Vorlagen (`template add/list/show/delete`, Schema-Version 6) mit `run --template NAME --var KEY=VALUE` und Platzhalterersetzung; `export <task_id> <datei.md>` schreibt einen Markdown-Bericht mit Status, Antwort, Verifikation, Trace und Attempts; `compare <a> <b> [--json]` zeigt Antwort-Diff, Token-Deltas und Verifikationsänderungen; `watch <datei>` beobachtet Inhalt und reiht bei Änderung einen deduplizierten Job ein, mit `--max-jobs`/`--max-polls`/`--timeout` für begrenzte und testbare Durchläufe. Fünf neue Testmethoden in `tests/test_product_workflows.py`; 266/266 Projekttests (lokal inkl. Harness-Tests 302/302, 3 übersprungen, 20,9 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 34 (Batch 23, N-96 bis N-100):** Block J komplett: `queue schedule --at` (plus `queue add --at`) hält Jobs bis zum Zeitpunkt `queued` (`jobs.scheduled_at`, Schema-Version 7); `queue work --webhook-url`/`AGENTLAB_WEBHOOK_URL` sendet einen `job_finished`-POST gegen einen lokalen Testserver, Fehler blockieren nicht; `archive export`/`import` übertragen Tasks mit Teilschritten, Attempts und Events als JSONL und erhalten alle IDs im Roundtrip; benannte Budget-/Policy-Profile pro Home (`profile set/list/show/delete`, `--profile`/`AGENTLAB_PROFILE`) isolieren ihre Werte; `quickstart` richtet das Home offline ein und zeigt einen wiederholbaren ersten Lauf. Fünf neue Testmethoden in `tests/test_product_workflows.py`; 271/271 Projekttests (lokal inkl. Harness-Tests 307/307, 3 übersprungen, 21,4 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 35 (Batch 24, I-04, I-05, I-07, I-08, I-12):** IDEAS_100-Grundlagen: `doctor --fix` repariert fehlende Home-Ordner, alte Job-Spalten und WAL-Dateien idempotent ohne Datenverlust; `queue work --until-done` mit `--time-limit` und kooperativem SIGTERM-Schutz gibt den Lease sauber frei; `run --dry-run` zeigt neben Token- auch Kostenschätzungen (`worst_case_cost_usd`, `fits_cost_budget`) ohne Modellaufruf; `run --from-file <datei|->` liest Ziele aus Datei/stdin mit identischem Plan; `doctor --env` maskiert Schlüssel, Tokens und URL-Zugangsdaten. Fünf neue Testmethoden in `tests/test_product_workflows.py`; 276/276 Projekttests (lokal inkl. Harness-Tests 312/312, 3 übersprungen, 17,8 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 36 (Batch 25, I-09, I-10, I-11, I-17, I-18):** `task rename`/`task delete` pflegen die referenzielle Integrität von Subtasks/Attempts/Events/Job-Verweisen; `init` lässt bestehende Homes ohne `--force` unverändert, `--force` ersetzt die DB erst nach Bestätigung; `agentlab.toml` (stdlib `tomllib`, `--config`) liefert Budget, Policy und Backend, CLI-Flags überschreiben die Datei; `trace --format jsonl` schreibt eine JSON-Zeile je Ereignis; `config show` zeigt effektive Budgets, Policy, maskiertes Backend und Router-Profile reproduzierbar. Fünf neue Testmethoden in `tests/test_product_workflows.py`; 281/281 Projekttests (lokal inkl. Harness-Tests 317/317, 3 übersprungen, 18,0 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 37 (Batch 26, I-13, I-14, I-15, I-16, I-19):** Einheitliche Exit-Codes (`0` Erfolg, `1` Fehler, `2` Pause, `3` Budget, `4` Lease-Verlust) inklusive Nutzungsfehlern und Dokumentation; globales `--quiet`/`--verbose` mit byte-gleichem JSON; `completion bash|zsh` aus dem Parser mit allen Befehlen und Optionen; `status --follow` pollt bis zum Ende und stoppt bei Strg+C sauber mit Exit 130; jeder CLI-Fehler nennt ein `Next:` mit konkretem Folgebefehl (Pause/Budget/Lease/Listen). Fünf neue Testmethoden in `tests/test_product_workflows.py`; 286/286 Projekttests (lokal inkl. Harness-Tests 322/322, 3 übersprungen, 18,6 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 38 (Batch 27, I-20, I-27, I-28, I-29, I-30):** Barrierefreie Textausgabe (ASCII-Fallback bei `NO_COLOR=1`, `AGENTLAB_ASCII=1` oder schmalen Terminals, gekürzte Zeilen) und Steuerzeichen-Bereinigung für `--json`/`--format jsonl`; Job-Prioritäten (`--priority`, Batch-Feld, Schema 8, Claim `priority DESC, id ASC`, stabile FIFO je Priorität); Heartbeat-Fehlerzähler mit Warnereignis nach 3 Fehlern ohne Job-Verlust; Dead-Letter-Queue nach N Fehlschlägen (`--dead-letter-after`, Standard 3, manueller Retry setzt Zähler/Grund zurück, kein automatisches Replay); forensische `job_events`-Tabelle (`queue events`) für Claim, Heartbeat, Reclaim und Abschluss inklusive SIGKILL-/Stale-Lease-Timeline. Fünf neue Testmethoden in `tests/test_product_workflows.py`, Schema-Erwartung und Forensik-Asserts erweitert; 291/291 Projekttests (lokal inkl. Harness-Tests 327/327, 3 übersprungen, 19,1 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 39 (Batch 28, I-32, I-33, I-35, I-39, I-40, I-41):** Storage-/Verifier-Block: `archive move` verschiebt alte `completed`-Tasks nach JSONL und löscht sie mit VACUUM aus der DB (Suche/Liste bleiben konsistent, Import stellt IDs wieder her); `db retain` begrenzt `attempts`, `events`, `job_events` und `knowledge` per Alter und schützt laufende Tasks/offene Jobs/genutztes Wissen; `queue export`/`import` übertragen offene Jobs idempotent mit gleichen IDs, Payloads und Prioritäten; Statistik-, CSV- und Regex-Verifier (Toleranz, Filter, Längen-/ReDoS-Schutz) waren bereits implementiert und werden als erledigt nachgewiesen und getestet. 3 neue Workflow-Tests und 1 neuer Verifier-Test; 295/295 Projekttests (lokal inkl. Harness-Tests 331/331, 3 übersprungen, 20,8 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 40 (Batch 29, I-47, I-51, I-52, I-53, I-54, I-55):** Verifier per Dekorator-Registry (`VERIFIER_REGISTRY`) statt if-Kette; unterscheidbare Timeouts mit verstrichener Zeit und Limit (`OperationTimeout`/Sandbox-Fehlertext); Host-Pfad-Maskierung mit `<home>`/`<repo>`/`<tmp>`/`<cwd>` und Regex-Fallback; AST-Allowlist erlaubt sichere `match`-, Comprehension- und Walrus-Formen und blockt Klassenmuster/private Captures/Comprehension-Walrus; seeded `random` bleibt im Sandbox-Kindprozess reproduzierbar ohne Elternwirkung; `agentlab verify "<beispiel>"` fragt die Antwort interaktiv ab und liefert denselben Pass/Fail-Exit-Code. 6 neue Testmethoden; 301/301 Projekttests (lokal inkl. Harness-Tests 337/337, 3 übersprungen, 19,0 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 41 (Batch 30, I-60, I-62, I-63, I-66, I-67, I-69, I-70):** Memory-&-Knowledge-Block: lexikalische Lehrensuche mit Fehlertext-Begriffen, Wissens-Konflikterkennung mit `memory conflicts`, komprimierte und deduplizierte Episoden (max. 300 Zeichen), `memory prompts --json` mit UCB-Werten und Rang, hartes Lehren-Prompt-Budget `MAX_LESSON_CHARS=500`, Wissens-Tags, `memory forget`/`knowledge delete` mit Grund im Eventlog und `knowledge audit`. 1 neue Testmethode; 302/302 Projekttests (lokal inkl. Harness-Tests 338/338, 3 übersprungen, 21,6 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 42 (Batch 31, I-42, I-43, I-44, I-45, I-46):** Tools/Sandbox/Verifier: Offline-Code-Recipes für `bisect_left`, `merge_sorted`, `top_k`; `openat2`/`O_TMPFILE`-Escape-Muster in der Seccomp-Maske; `doctor --sandbox-probe` mit Modus und Grund; neuer Verifier `schema`/`json_schema` für strukturierte JSON-Ausgaben; verdichtete Retry-Feedbacks. 1 neuer Subprozess-Test; 303/303 Projekttests (lokal inkl. Harness-Tests 339/339, 3 übersprungen, 19,5 s). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 43 (Batch 32, I-48, I-49, I-50, I-64, I-65):** Bereits vorhandene Implementierungen verifiziert und markiert: Property-Test für Rechenparser, Planner-Fuzz, Verifier-Ressourcenprofil, Reparaturmuster-Statistik und Modell-Bootstrap-CI. Keine Codeänderungen; 303/303 Projekttests. Reproduzierbarkeitsmanifest unverändert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 44 (Batch 33, I-61, I-68, I-72, I-84):** Optionaler lokaler Embedding-Adapter mit deterministischem Fallback und `Memory.semantic_search`; Fehlermuster-Clustering in Store/Memory; `estimate_plan` mit `subtask_estimates` und `over_budget_subtasks`; Plan-Reparatur bei Schemafehlern per Retry-Anfrage (I-71, unverifiziert/offen). 4 neue Testmethoden; 307/307 Projekttests (lokal inkl. Harness-Tests 343/343, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 45 (Batch 34, I-71, I-74, I-76, I-77, I-78, I-79, I-80, I-82, I-83, I-85, I-88, I-89, I-92, I-93, I-95, I-96, I-98, I-99, I-100):** Verbleibende Ideen verifiziert und als umgesetzt markiert; Planner-Retry-Test (`PlanRepairTests`) und `cost_calibration` (I-95) mit Test; embeddings-Import ohne Guard-Umgehung. 2 neue Testmethoden; 309/309 Projekttests (lokal inkl. Harness-Tests 345/345, 3 übersprungen). Reproduzierbarkeitsmanifest erneuert. `SOURCE_CODE.md` nicht neu erzeugt.
- **Iteration 46 (Batch 35, Härtung):** Stichprobe von 10 zitierten Tests (alle gefunden und relevant, keine Haken zurückgenommen); Testsuite zweimal in zufälliger Reihenfolge grün (345/345, 0 Flaky); Mutationsprobe in engine.py, store.py und verification.py rot und zurückgesetzt. `SOURCE_CODE.md` nicht neu erzeugt.
- **Tests:** 301/301 automatisierte Projekttests bestanden (lokal inkl. nicht versionierter Harness-Tests 337/337, 3 übersprungen) (Unit, Integration, Sicherheit inkl. Namespace-Sandbox, Seccomp, `O_TMPFILE`, Host-Pfad-Maskierung, Comprehension-Allowlist, seeded `random` und `print`-Abfang, Pfadprüfung/Secret-Maskierung/Limits/busy_timeout/Backup-Crash-Test, Multi-Prozess-Queue/Leases/SIGKILL-Recovery/Idempotenz, Betriebswerkzeuge `doctor`/`backup`/`version`/Queue-Verwaltung inkl. Labels und Batch-Aktionen/Wissens-Export-Import, Schema-Migration, Korpus-Ground-Truth, Latenz-Perzentile, Benchmark-Vergleich, `--only`/Zeitlimits/JSONL, Kategorie-CI/Überlappung, Freitext-Leakage, Permutationstest, Multi-Seed-Läufe, Kostenabweichung, Reproduzierbarkeitsmanifest, Experiment-Archiv-Schema, Queue-Purge, kooperativer Abbruch, 20 Freitextaufgaben, Einheiten-/Datums-/Prozent-Verifier, Tageskostenlimit, Lehren-Abwertung, Token-Kalibrierung, Multi-Seed-Aggregation, Korpus mit 100 Aufgaben, Last, CLI, Evolution, Budgetreservierung, Plan-Reparatur, Planerbudget, Lehrengewichtung, Rubric-Grading, Online-Adapter/Online-Modus, Property-/Fuzz-Tests, Doku-Linkprüfer, Benchmark-Schema, Coverage-HTML, Makefile, Pre-Commit-Hook, Changelog, Beispiele, Batch-JSONL, Templates, Task-Export/-Vergleich, Watch, Zeitplanung, Webhooks, Task-Archiv, Profile, Quickstart, Doctor-Fix/Env, Until-Done/SIGTERM, Dry-Run-Kosten, From-File, Task-Rename/-Delete, Init-Force, agentlab.toml, Trace-JSONL, Config-Show, Exit-Codes, Quiet/Verbose, Completion, Status-Follow, Fehler-Hinweise, Barrierefreie Ausgabe, Job-Prioritäten, Heartbeat-Fehlerzähler, Dead-Letter-Queue, Job-Events, Aufgaben-Archiv-Move, Retention, Queue-Export/-Import, Statistik-/CSV-/Regex-Verifier, Verifier-Registry, Timeout-Diagnose, Pfadmaskierung, AST-Allowlist, seeded Random, interaktives Verify), Laufzeit 19,0 s.
- **Wheel-Build:** erfolgreich (`agentlab-0.1.0-py3-none-any.whl`, 97.717 Bytes nach Iteration 11).

**Zentrale Ehrlichkeitseinschränkung:** Das Offline-Backend versteht dokumentierte strukturierte Operationen und bekannte Code-Rezepte; es misst Orchestrierungsmechanik, nicht Frontier-LLM-Qualität. Die Online-Evaluation nutzt ein kleines quantisiertes CPU-Modell mit 30 Aufgaben und einer Wiederholung. Die Erfolgs-Konfidenzintervalle überlappen; die Ergebnisse sind nicht statistisch signifikant und nicht auf größere Modelle übertragbar. `general` hat weiterhin keinen inhaltlichen Prüfer.

---

## 2. Auftrag, Umfang und Leitprinzipien

Der Auftrag verlangte ein innovatives, leistungsfähiges, selbstoptimierendes Multi-Agenten-System mit eigenständiger Zerlegung, dynamischer Agentenkoordination, parallelen Lösungswegen, Ergebnisvergleich, Fehlerbehebung, dauerhaftem Gedächtnis, Lernen aus Fehlern, messbarer Prompt-Optimierung, dynamischer Modellwahl, Ressourcenminimierung, Langläufer-Fähigkeit, Fortsetzbarkeit, isolierter Komponentenverbesserung und reproduzierbaren Benchmarks.

Umgesetzt wurde der Auftrag als **verifizierbare Orchestrierungsschicht** mit diesen Leitprinzipien:

1. **Kontrolle außen, Kreativität innen:** deterministische äußere Schleife; Modellaufrufe dürfen stochastisch sein.
2. **Unabhängige Verifikation:** kein Agent bewertet seine eigene Lösung; strukturierte Aufgaben werden deterministisch nachgerechnet, Code wird in einer Sandbox mit AST-Allowlist, Ressourcenlimits, Namespace-Isolation und Seccomp-BPF getestet.
3. **Fehler als Trainingsdaten:** stabile Fehlersignaturen, Reflexionen und Fix-Hinweise fließen in spätere Prompts.
4. **Standardmäßig kostenlos und lokal:** keine API-Schlüssel, keine Netzwerkabhängigkeit im Standardbetrieb; kostenpflichtige Modelle sind budgetgesperrt.
5. **Isolation vor Selbstveränderung:** Policy-Kandidaten laufen in frischen Subprozessen mit bereinigter Umgebung; nur gemessene Verbesserungen werden übernommen.
6. **Keine erfundenen Ergebnisse:** Alle Zahlen stammen aus gespeicherten Rohdaten; Forschungsliteratur ist als solche zitiert.

Die vollständige Anforderungs-Matrix steht in [MISSION.md](MISSION.md).

---

## 3. Recherche: Stand, Schwächen, Konsequenzen

Die Recherche ist ausführlich in [KNOWLEDGE.md](KNOWLEDGE.md) mit 35 Primärquellen dokumentiert. Kurzfassung:

| System/Arbeit | Kern | Berichtete Schwäche | Konsequenz für AgentLab |
|---|---|---|---|
| AutoGen | Konversations-Multi-Agenten | API-/Debugging-Grenzen, teure Gruppenchats; Repository 2026 archiviert | kein freier Mehrparteienchat; expliziter DAG |
| CrewAI | Rollen-Crews + deterministische Flows | wenig unabhängige Evidenz; Delegation erzeugt Kontextkosten | Ablauf deterministisch, Rollen klein |
| LangGraph | Graph mit Checkpointer | Checkpoints an Super-Step-Grenzen; Seiteneffekte bei Retry | Speicherung nach jedem Teilschritt/Versuch |
| MetaGPT / ChatDev | SOP-/Rollen-Dialoge | hohe Tokens (MetaGPT 31.255 vs. ChatDev 19.292), Fehlerpropagation, Proxy-Evaluation | strukturierte Artefakte statt Dialog |
| OpenHands / SWE-agent | Code-Agenten mit Sandbox/ACI | hohe Laufkosten (OpenHands ca. 6.900 USD pro SWE-bench-Lauf), Interface-Fragilität | feste Tools, getrennte Verifikation, Budget-Guard |
| AFlow / DSPy | Workflow-/Prompt-Optimierung | Suchkosten, Overfitting, Metrikabhängigkeit | kleine Kandidatenbibliothek, konservativer Gate, getrennter Test-Split |
| Reflexion / Voyager | Selbstreflexion, Skill-Bibliothek | Selbstbewertung unzuverlässig, Kontextkontamination | deterministische Verifier, begrenzte Lehren |
| Agentless | feste Pipeline | starke, billige Baseline (32 % SWE-bench Lite für Ø 0,70 USD) | Einzelagent-Baseline im Benchmark |
| Mixture-of-Agents | Proposer/Aggregator | teuer, präferenzbasierte Evaluation | Mehrheitsvotum nur unter verifizierten Kandidaten |
| MAST („Why Do Multi-Agent LLM Systems Fail?“, NeurIPS 2025) | 14 Fehlermodi in 3 Kategorien | kein universell besseres Design; Fehlerklassen verschieben sich | Fehler als Signaturen, explizite Prüfung, Budgets |

**Übertragene Erkenntnis:** Der größte Hebel liegt nicht in mehr Agenten oder längeren Dialogen, sondern in klarer Kontrolle, unabhängiger Verifikation, Budgetierung, Persistenz und ehrlicher Evaluation. AgentLab ist entsprechend um diese fünf Punkte herum gebaut.

---

## 4. Architektur und Implementierung

Vollständige Beschreibung: [ARCHITECTURE.md](ARCHITECTURE.md).

```text
Ziel → Planner (strukturiert | LLM-JSON, validiert) → DAG
     → Engine (Budget-Guard, Ready-Set, parallele Batches, Checkpoints)
     → Worker (AgentFactory, Prompt-UCB, Best-of-k, ModelRouter)
     → Verifier (Neuberechnung | AST-Sandbox) → Feedback/Reflexion oder Erfolg
     → deterministischer Integrator (part1=… | part2=…)
     → SQLite (Tasks, Subtasks, Attempts, Events, Memory, Stats, Experiments, Jobs)
     → optional: Queue-Wiederaufnahme, isolierte Policy-Evolution
```

**Kernmodule (alle im Paket `agentlab/`):**

| Modul | Aufgabe |
|---|---|
| `planner.py` | strukturierte Zerlegung, Code-Checks, LLM-Planvalidierung (Kahn-Zyklusprüfung, Erreichbarkeit, Limits), deterministische Plan-Reparatur (`reclassify`, `split`, `escalate_general`), Komposition |
| `agents.py` | `AgentFactory`, `Worker` mit parallelen Kandidaten, Verifier-Retries, Reflexion, Mehrheitsvotum |
| `verification.py` | unabhängige Prüfer je Art; Code-Sandbox-Aufruf |
| `tools.py` | sicherer AST-Rechner, Textstatistik/-transformation, Datensatzmetriken, Logikparser, Code-Sandbox mit Prozess- und Namespace-Isolation und Seccomp-BPF, geprüfte Code-Rezepte |
| `router.py` / `models.py` | Modellwahl nach Qualität/Kosten/Latenz/Erfahrung; Offline-Backend; OpenAI-kompatibler HTTP-Adapter mit Format-/Planungshinweisen |
| `prompts.py` | Rollenprompts, vier Varianten, UCB1, feste Basisvariante |
| `store.py` / `memory.py` | SQLite-Schema, Fehlersignaturen, Reflexionen, Lehren-Erfolgsbilanz und Pensionierung, Wissen, Statistik, Experimente, Job-Queue |
| `engine.py` / `budget.py` | DAG-Schleife, Plan-Reparatur, Pause/Resume, Crash-Recovery, Budgets inkl. Planerreservierung |
| `evolve.py` / `sandbox_worker.py` | isolierte Policy-Evaluation, Annahme-Gate, Hill-Climbing |
| `corpus.py` / `freetext.py` / `benchmarks.py` / `reporting.py` | 28 Offline-Aufgaben, 10 Freitextaufgaben mit Rubrics, Einzelagent-Baseline (offline/online), Bewertung, Kennzahlen, Skalierbarkeit, automatische Berichte `BENCHMARKS.md`/`BENCHMARKS_ONLINE.md` |
| `online_eval.py` | echte LLM-Evaluation: Nur-Online-Umgebung, Server-Metadaten, 30-Aufgaben-Lauf, Rohdaten und Bericht |
| `cli.py` / `app.py` | Kommandozeile, Fassade, Nur-Online-Modus |

**Sicherheitsdesign:** AST-Allowlist für Code und Checks, Verbote für private Attribute, Dunder-Namen, `eval/exec/open`, `format`/`format_map`, nicht freigegebene Importe; Subprozess mit `-I -S`, bereinigtem Environment, CPU-/Speicher-/Datei-/Deskriptorlimits. Standardmäßig (`AGENTLAB_SANDBOX_ISOLATION=auto`), wenn Namespaces und Seccomp verfügbar sind, läuft die Harness zusätzlich in eigenen User-, Mount-, Netz- und PID-Namespaces: Root read-only, `/tmp` als 8-MiB-tmpfs, kein Netz, gemappte UID 0, Harness per stdin; Timeout beendet die Prozessgruppe per `SIGKILL`. Darin installiert die Harness vor dem eigenen Code einen Seccomp-BPF-Filter per `prctl` (x86_64/aarch64, getestet x86_64): 127 Syscall-Namen (Netzwerk, Prozesse/`exec`, `ptrace`, Namespaces/Mount, Kernel-Funktionen, Dateiänderungen inkl. Metadaten/xattr, Signale, IPC u. a.) und schreibendes `open`/`openat` liefern `EPERM`; Lesen bleibt erlaubt. Fehlen Namespaces oder Seccomp, greift in `auto` die Prozess-Sandbox (ohne Filter); `strict` verweigert die Ausführung, `off` deaktiviert Namespace und Seccomp. Das ist **keine** Container-Isolation (kein AppArmor, keine cgroups, kein Container); alle Dateien bleiben lesbar. Grenzen sind in [ARCHITECTURE.md](ARCHITECTURE.md) und [ERRORS.md](ERRORS.md) dokumentiert.

**Fortsetzbarkeit und Budgets:** Step-/Zeit-/Token-/Kosten-/Agentenbudgets; `resume` setzt `running`/`failed` auf `pending`, lässt `done` unangetastet, rekonstruiert Nutzung aus `attempts`. Queue reiht bei Step-/Zeitpausen automatisch einen Resume-Job ein, bei Budgetpausen nicht (verhindert Endlosschleifen). Vor jedem Worker- und jedem optionalen LLM-Planeraufruf reserviert der Guard atomar geschätzte Prompt-Tokens + `max_output_tokens` und die Worst-Case-Kosten aller erschwinglichen Modelle; bei Überschreitung wird vor dem Aufruf pausiert (Planer: `planner_pending=true`, erneute Planung beim Resume). Fehlgeschlagene Teilschritte repariert die Engine deterministisch (`reclassify`, `split`, `escalate_general`), begrenzt durch `max_replans` (Standard 2).

**Isolierte Selbstoptimierung:** Kandidaten-Policies (nur validierte Daten: `explore`-Map und `prompt_strategy`) laufen in `python -I` mit minimaler Umgebung ohne API-Schlüssel und temporärem Home. Baseline und Kandidat laufen abwechselnd in Blöcken innerhalb desselben Worker-Prozesses (Standard 3 Wiederholungen). Annahme-Gate: keine schlechtere Qualität; bei gleicher Qualität ≥ 2 % weniger Tokens und ≤ 15 % mehr gepaarte mittlere Latenz; bei Qualitätsgewinn ≤ 25 % mehr Tokens und ≤ 25 % mehr mittlere Latenz. Die Verbesserung betrifft Policy-Komponenten, nicht beliebigen Quellcode.

---

## 5. Installation und Benutzung

### 5.1 Voraussetzungen

- Python ≥ 3.10 (getestet mit 3.12.3)
- Keine externen Laufzeitabhängigkeiten
- Optional für echte Modelle: OpenAI-kompatibler HTTP-Endpunkt (z. B. lokales Ollama)

### 5.2 Start ohne Installation (getesteter Standardweg)

```bash
python3 -m agentlab init
python3 -m agentlab run "What is (13 + 7) * 5 - 12 / 4?"
python3 -m unittest discover -s tests
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
```

### 5.3 Installation in einer virtuellen Umgebung

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
agentlab --help
```

**Status dieser Prüfung:** In der Entwicklungs-VM blockierte PEP 668 ein `pip install -e .` in der Systemumgebung; eine frische venv enthielt kein `setuptools`. Es wurde kein `--break-system-packages` verwendet. Stattdessen wurde der Wheel-Build erfolgreich verifiziert:

```bash
python3 -m pip wheel . --no-build-isolation --no-deps -w dist/
# agentlab-0.1.0-py3-none-any.whl, 95.197 Bytes (Stand Iteration 10)
```

Die Editable-Installation ist daher hier nicht end-to-end verifiziert; `python3 -m agentlab` und die Testsuite sind es.

### 5.4 Wichtige Befehle

```text
agentlab run "<ziel>" [--max-steps N --max-tokens N --max-cost-usd X --max-seconds S
                       --max-agents N --max-parallel N --max-attempts N --planner auto|structured|llm]
agentlab resume <task_id> [Budget-Overrides]
agentlab status [task_id] [--json]
agentlab trace <task_id> [--json]
agentlab knowledge add <kind> <key> <content> | list | search <query>
agentlab memory errors|reflections|lessons [kind] | prompts [--role R] | models
agentlab queue add --goal "<ziel>" | --resume-task <id>
agentlab queue work --limit N [--max-steps 1]
agentlab evolve [--candidates N --seed S --split dev --out DATEI]
agentlab benchmark [--repeats 3 --seed 20261218 --out ... --md BENCHMARKS.md]
agentlab benchmark-online --base-url URL --model NAME [--repeats 1 --seed S --out ... --md BENCHMARKS_ONLINE.md]
agentlab stress [--parts 2,4,8,16,32 --parallel 1,4,8 --repeats 2]
agentlab policy show|reset
agentlab init
```

Global: `--home <verzeichnis>` vor dem Unterbefehl oder `AGENTLAB_HOME`; Standard `~/.agentlab`.

**Exit-Codes von `run`/`resume`:** 0 = abgeschlossen, 2 = pausiert (Checkpoint gespeichert), 1 = Fehler.

### 5.5 Echtes Modell anbinden (optional)

```bash
export AGENTLAB_BASE_URL="http://127.0.0.1:11434/v1"
export AGENTLAB_MODEL="<installiertes Modell>"
export AGENTLAB_API_KEY=""               # optional, wird nicht geloggt
export AGENTLAB_LOCAL=1
# optional: AGENTLAB_MODEL_QUALITY, AGENTLAB_MODEL_LATENCY_MS,
# AGENTLAB_PROMPT_COST_PER_1K, AGENTLAB_COMPLETION_COST_PER_1K, AGENTLAB_MODEL_TIMEOUT_S
python3 -m agentlab run "<aufgabe>"
```

Bei `--max-cost-usd 0` (Standard) blockiert der Router kostenpflichtige Modelle. Für gehostete Modelle müssen Preise und ein Kostenbudget gesetzt werden. Der Adapter wurde in Iteration 6 end-to-end mit einem echten lokalen Modell geprüft: `llama.cpp` `1.2.0-dev` (Build `b13435`, Commit `0c93da0d7`) als OpenAI-kompatibler Server auf `127.0.0.1:11434/v1`, CPU, 2 Threads, Kontext 2048, 1 Slot; Modell `Qwen2.5-1.5B-Instruct` Q4_K_M (`qwen2.5-1.5b-instruct-q4_k_m.gguf`, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`). Modell und Binärdatei liegen ignoriert unter `.llm/` und sind nicht im Repository.

```bash
LD_LIBRARY_PATH=.llm/llama/llama-b13435 .llm/llama/llama-b13435/llama-server \
  -m .llm/models/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --host 127.0.0.1 --port 11434 -c 2048 -t 2 -np 1 --no-webui
python3 -m agentlab benchmark-online --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5-1.5b-instruct --repeats 1 --seed 20261218 \
  --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md
```

Der Adapter ergänzt knappe Formatregeln je Aufgabentyp und einen Planungshinweis; Code-Fences werden extrahiert. Der Online-Modus nutzt ausschließlich das echte Modell (`include_offline=False`). Die vollständige Messung steht in Abschnitt 7.6 und [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md).

---

## 6. Tests und Qualitätssicherung

**Befehl:** `python3 -m unittest discover -s tests`  
**Ergebnis:** `Ran 141 tests in 13.261s — OK` (Iteration 10).

| Testdatei | Schwerpunkt | Inhalt (Auszug) |
|---|---|---|
| `test_tools.py` | Unit/Sicherheit | exakte Arithmetik, Funktionslimits, Text/Datensatz/Logik, Sandbox-Rezepte, partielle Code-Checks, 9 Angriffsmuster, injizierte Checks, Timeout, Laufzeitfehler |
| `test_planner.py` | Unit | Multi-Part-, Einzel- und Code-Pläne, Validierungsfehler inkl. Zyklus, LLM-JSON-Parsing, Fencing, ID-Bereinigung, Komposition |
| `test_replan.py` | Unit/Integration | Plan-Reparatur (`reclassify`, `split`, `escalate_general`, Strategie-Deckel, `max_replans`-Grenzen), Engine-Szenarien mit simuliertem Planer, Eingaben-Füllung bei LLM-Plänen, Planerbudget (Token- und Kostenpause, Resume mit erneuter Planung) |
| `test_store.py` | Unit/Integration | Tasks, Subtasks, Attempt-Nutzung nach Resume, Events, Prompt-/Modellstatistik, Fehlergedächtnis, Lehren-Deduplizierung, Lehren-Nützlichkeit (hilfreich vor schädlich, Pensionierung), Wissen, Experimente, Jobs, SQL-Injection-Inertheit |
| `test_engine.py` | Integration | End-to-End offline, Planung mit skriptgesteuertem LLM, ungültiger Plan-Fallback, Pause/Resume (Schritte, Tokens, Agenten), Crash-Recovery, Retry mit Feedback, dauerhafte Lehren inkl. Ausgangsverbuchung, Exploration, Votum, Scope-Prompts, Budgetreservierung (paralleler 3-Worker-Task, 50-Token-Limit, Kostenbudget) |
| `test_prompts_router.py` | Unit/Integration | UCB-Exploration/Exploit, feste Basis, Router-Budgetfilter, `requires_general`, adaptive Modellwahl, Kostenschranke `cost_upper_bound`, Fallback, HTTP-Adapter (Erfolg + 503) |
| `test_evolve.py` | Integration | Policy-Validierung, Gate-Fälle (2-%-Token-Schwelle, +15-%-Latenzschwelle, Median-Rauschen), isolierte Einzel- und gepaarte Baseline/Kandidat-Evaluation, Adoption, Persistenz, 3 Wiederholungen |
| `test_benchmarks.py` | Unit/Integration | Ground-Truth-Vergleich, Teilpunkte, Korpusintegrität, Einzelagent, Systemläufe, Kennzahlen, Bootstrap-Konfidenzintervalle, kleine Skalierbarkeit, T-C3 mit Demo-`print` (4/4) |
| `test_online_eval.py` | Unit/Integration | Freitextintegrität (10 Aufgaben), Rubric-Grading (voll/teilweise/fehlgeschlagen), Code-Fence-Extraktion, Nur-Online-Router, Adapter-Format-/Planungshinweise, Online-Benchmark gegen Fake-HTTP-Server, Fehlkonfiguration, Abwärtskompatibilität der Kennzahlen |
| `test_security.py` | Sicherheit | 11 blockierte Code-Muster, Speicherbombe, injizierte Checks, Plan-Injection, Policy-Injection, Prompt-Härtung; Namespace-Sandbox allein (`seccomp=False`): read-only Root (`EROFS`), kein Netz (`ENETUNREACH`), tmpfs `/tmp`, UID 0/PID 1; volle Sandbox: `Seccomp: 2`, `Seccomp_filters: 1`, `EPERM` für Socket/Fork/Exec/Schreiben sowie `open` `O_RDONLY|O_TRUNC`, `openat` `O_RDWR`, `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2`, `utime`, Lesen erlaubt, Timeout, Fallback und Strict-Modus (auch ohne Seccomp per Mock); `print`-Abfang: kein Marker-Leak, `file=` abgelehnt, große Ausgabe begrenzt |
| `test_load.py` | Last | 12 Aufgaben über 4 Threads auf geteilter App/DB, 24-Teile-DAG mit Breite 8 inkl. linearer Tokengrenze |
| `test_cli.py` | Integration | Run/Status/Trace/JSON, Pause/Resume, Queue-Auto-Fortsetzung über 4 Jobs, Knowledge/Memory/Policy/Init, Fehlerfälle |

**Gefundene und behobene Fehler:** Die erste Testrunde deckte 16 Probleme auf, darunter zwei echte Logikfehler (Zyklen wurden bei reiner Erreichbarkeitsprüfung übersehen; Blattberechnung im LLM-Planer invertiert). In den Iterationen 3–5 kamen fünf weitere Punkte hinzu: instabiler Evolutions-Gate (E-16), doppelte Lehren (E-17), weiches Tokenbudget (E-15), nicht reserviertes Planerbudget und eingabenlose LLM-Teilschritte (E-18) sowie die Rückkehr einer pensionierten Lehre über das Fehlermuster (E-19). In Iteration 6 kamen E-20 (Code-Fences abgelehnt, behoben), E-21 (zu dichter Single-Format-Hinweis, behoben), E-22 (LLM-Planer fehlklassifiziert/überzerlegt Freitext, teilweise gemildert) und E-23 (`print`-Demoaufrufe scheiterten an der Sandbox) hinzu. In Iteration 7 kam kein neuer Entwicklungsfehler hinzu; die Code-Sandbox wurde um Namespace-Isolation gehärtet (R-02, Erkenntnis E-14 in [KNOWLEDGE.md](KNOWLEDGE.md)). In Iteration 8 wurde E-23 behoben: `print` ist erlaubt und wird in einem Puffer von höchstens 4096 Zeichen abgefangen (Erkenntnis E-15 in [KNOWLEDGE.md](KNOWLEDGE.md)). In Iteration 9 kam kein neuer Entwicklungsfehler hinzu; die Sandbox erhielt einen Seccomp-BPF-Filter. In Iteration 10 deckte das Review E-24 auf (Datei-Metadaten-Syscalls wurden nicht per Seccomp blockiert) und behob es (Erkenntnis E-16 in [KNOWLEDGE.md](KNOWLEDGE.md)); 141/141 Tests bestanden. Alle Ursachen und Behebungen sind in [ERRORS.md](ERRORS.md) protokolliert. Die Sicherheits- und Lasttests sind keine vollständige formale Verifikation, sondern gezielte Regressionstests.

**Nicht verifiziert:** größere/gehostete/kostenpflichtige LLMs, mehrere Wiederholungen/Seeds online, signifikante Unterschiede (nur Bootstrap-Intervalle), inhaltlicher `general`-Prüfer, AppArmor-/cgroups-/Container-Härtung (AppArmor-Parser und Container-Werkzeuge fehlen; cgroup-Verzeichnis nicht schreibbar, cgroup2-Mount im User-Namespace verweigert; die Namespace- und Seccomp-Escape-Suite ist getestet, der Fallback ohne Namespaces oder Seccomp nur per Mock; kein Lauf auf aarch64), Multi-Prozess-Schreibbetrieb auf einer DB, isolierte Wirkung von Plan-Reparatur/Lehren mit echtem Modell, Editable-Installation in dieser VM (der Offline-Benchmark wurde in Iteration 10 mit aktiver Sandbox neu gemessen). T-C3 bleibt im echten Modelllauf inhaltlich erfolglos (3/4 bzw. 1/4 Checks), obwohl `print` nicht mehr blockiert.

---

## 7. Experimente und tatsächliche Benchmark-Ergebnisse

Vollständige Methodik, Tabellen und Diskussion: [BENCHMARKS.md](BENCHMARKS.md) (Offline), [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md) (echtes lokales LLM), [EXPERIMENTS.md](EXPERIMENTS.md). Rohdaten: [benchmark.json](benchmarks/results/benchmark.json) (240 Records, offline, Iteration 10 mit Namespace+Seccomp-Sandbox), [benchmark_online.json](benchmarks/results/benchmark_online.json) (60 Records, online), [t_c3_recheck.json](benchmarks/results/t_c3_recheck.json) (T-C3-Recheck, Iteration 8), [sandbox_overhead.json](benchmarks/results/sandbox_overhead.json) (Sandbox-Overhead und Escape-Probes, Iteration 10; Iteration 9 und 7 archiviert als `sandbox_overhead_iteration9.json`, `sandbox_overhead_iteration7.json`), Iteration-5-Experimente [iteration5_experiments.json](benchmarks/results/iteration5_experiments.json), [benchmark_iteration1.json](benchmarks/results/benchmark_iteration1.json).

### 7.1 Versuchsaufbau

- **Korpus:** 28 Aufgaben mit handgeschriebener Ground Truth: 14 `multi_part`, 8 `single_part`, 6 `code`. Dev-Split 8 Aufgaben (nur Evolution), Test-Split 20 Aufgaben (Hauptvergleich).
- **Backend:** `offline-v1`, deterministisch, lokal, kostenlos; Tokenzahlen aus Zeichenlängen geschätzt; keine echten LLM-Aufrufe.
- **Bewertung:** unabhängig von AgentLab-Verifiern; Zahlen mit Toleranz 1e-6, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in Subprozessen. `success` = volle Punktzahl.
- **Wiederholungen:** 3 je System/Aufgabe, Seed 20261218, frische temporäre Homes.
- **Systeme:** `single` (ein Aufruf, kein Planner/Tool/Retry), `agentlab_v0` (Initial-Policy `explore.code=2`, UCB, Breite 4), `agentlab` (evolvierte Policy `explore={}`, `fixed_base`, Breite 4), `agentlab_serial` (dieselbe evolvierte Policy, Breite 1).

### 7.2 Hauptergebnisse (finaler Lauf)

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | Agenten/Aufgabe | `pass^3` | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 50,0 % | 0,17 / 0,10 | 0,17 | 1,00 | 1,00 | 50,0 % | 100 % |
| `agentlab_v0` | 100,0 % | 1,000 | 393,52 | 393,52 | 0,0 % | 21,37 / 3,73 | 4,24 | 2,30 | 2,60 | 100,0 % | 100 % |
| `agentlab` | 100,0 % | 1,000 | 301,90 | 301,90 | 0,0 % | 18,31 / 3,65 | 3,45 | 2,10 | 2,60 | 100,0 % | 100 % |
| `agentlab_serial` | 100,0 % | 1,000 | 301,90 | 301,90 | 0,0 % | 17,90 / 3,13 | 3,17 | 2,10 | 2,60 | 100,0 % | 100 % |

Kosten: 0,00 USD. **Kategorien (Erfolg / Tokens pro Aufgabe):**

| System | `code` | `multi_part` | `single_part` |
|---|---|---:|---:|
| `single` | 100,0 % / 149,5 | 0,0 % / 103,1 | 100,0 % / 46,0 |
| `agentlab_v0` | 100,0 % / 668,8 | 100,0 % / 451,0 | 100,0 % / 114,2 |
| `agentlab` | 100,0 % / 322,8 | 100,0 % / 412,6 | 100,0 % / 103,5 |

**Deutung:** Der Unterschied entsteht bei mehrteiligen Aufgaben: Der Einzelagent kann sie mit dem begrenzten Offline-Backend nicht zuverlässig in einem Durchgang lösen und lehnt sie ab; AgentLab zerlegt sie, verifiziert jeden Teil und integriert deterministisch. Bei Einzel- und Code-Aufgaben sind beide erfolgreich; AgentLab zahlt dort Tokens für Verifikation und Orchestrierung. Die mittlere Latenz wird von Code-Sandbox-Läufen dominiert; der Median liegt in Iteration 10 bei 3,65 ms. Die Latenzwerte schwanken auf der geteilten VM zwischen Läufen (Iteration 4: 23,45 ms, Iteration 5: 21,07 ms, Iteration 7: 24,91 ms, Iteration 10: 18,31 ms bei identischer Policy und identischen Tokens; Code-Latenz Iteration 10: 79,83 ms, Iteration 7: 101,9 ms; die Iteration-10-Werte enthalten die aktive Namespace+Seccomp-Sandbox); Latenzunterschiede werden nicht als Effekt interpretiert. Tokens, Aufrufe und Erfolgsquote der Policy `fixed_base` sind stabil. `agentlab_v0` (UCB mit Code-Exploration `k=2`) schwankte in zwei Läufen um ca. 0,4 % bei Tokens (392,1 vs. 393,5), weil parallele Worker den gemeinsamen Prompt-Statistikstand in nicht festgelegter Reihenfolge aktualisieren; die evolvierte Policy `fixed_base` ist davon nicht betroffen (301,90 Tokens in jedem Lauf).

**95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples):** `single` Erfolg 30,0–70,0 %, Tokens 78,6–111,9; `agentlab_v0` Erfolg 100–100 %, Tokens 297,8–484,4; `agentlab` Erfolg 100–100 %, Tokens 239,8–361,6. Die Intervalle zeigen: Die Erfolgsquote von AgentLab ist bei 100 % gesättigt, der Token-Mittelwert hat rund ±20 % Breite. Der Vergleich ist **kein** Nachweis für die Überlegenheit von Multi-Agenten mit starken LLMs.

### 7.3 Isolierte Policy-Evolution

Dev-Split, Start-Policy `explore={'code':2}`, UCB. Baseline und Kandidat liefen abwechselnd in Blöcken innerhalb eines isolierten Subprozesses (3 Wiederholungen). 6 Kandidaten, 2 Adoptionen:

| Kandidat | Tokens/Aufgabe | Mittlere Latenz gepaart (Basis → Kandidat, ms) | Qualität | Übernommen |
|---|---:|---:|---:|---|
| `lean-exploration`: `explore={}`, UCB | 301,25 | 29,5 → 26,3 | 1,0 | **ja** (−19,3 % Tokens) |
| `deep-code-exploration`: `code=3` | 444,96 | 26,0 → 33,9 | 1,0 | nein (mehr Tokens) |
| `broad-two-way`: `code=2, calculate=2` | 433,92 | 23,6 → 29,0 | 1,0 | nein (mehr Tokens) |
| `fixed-base-prompts`: `code=2`, fixed_base | 352,88 | 22,4 → 26,9 | 1,0 | nein (mehr Tokens als aktive Policy) |
| `lean-fixed-base`: `explore={}`, fixed_base | 280,12 | 24,1 → 24,6 | 1,0 | **ja** (−7,0 % Tokens) |
| `deep-code-four`: `code=4` | 516,12 | 25,8 → 33,4 | 1,0 | nein (mehr Tokens) |

Dev-Tokens 373,38 → 280,12 (−25,0 %), Qualität unverändert 1,0. Die Endpolicy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` war auch im Iterations-5-Lauf dieselbe; die absoluten Latenzwerte dieses Laufs liegen niedriger als im vorigen Lauf (geteilte VM). **Stabilität über 5 Seeds (3 Wiederholungen, 6 Kandidaten):** Mit dem alten ungepaarten Gate war die Endpolicy nur 3/5 `fixed_base`; mit gepaarter Median-Latenz zwar 5/5, aber `lean-exploration` nur 3/5; mit dem finalen Gate (gepaarte mittlere Latenz) wurden `lean-exploration` 5/5 und `lean-fixed-base` 5/5 angenommen, Endpolicy 5/5. Der Median schwankte bei `lean-exploration` zwischen gepaarten Läufen um bis zu +48,7 %, die mittlere Latenz blieb in zwölf gepaarten Vergleichen (je Kandidat sechs) innerhalb von +2,6 %. Rohdaten: `evolution_stability*.json`.

### 7.4 Ablationen und Iterationen

- **Initial-Policy vs. evolvierte Policy (Test, Iteration 10):** Tokens 393,52 → 301,90 (−23,3 %); Code 668,8 → 322,8 (−51,7 %); `multi_part` 451,0 → 412,6 (−8,5 %); `single_part` 114,2 → 103,5 (−9,3 %); Erfolgsquote konstant 100 %; Modellaufrufe 2,30 → 2,10.
- **Iteration 2 → Iteration 3/4 (Test):** 325,48 → 301,90 Tokens (−7,2 %); Code 334,25 → 322,75; `multi_part` 448,17 → 412,60; `single_part` 115,17 → 103,50; Erfolgsquote und Qualität unverändert.
- **Iteration 1 → Iteration 2 (Prompt-Scoping):** Gesamt-Tokens 392,15 → 325,48 (−17,0 %); `multi_part` 581,77 → 448,17 (−23,0 %); Code unverändert 334,25; mittlere Latenz 19,50 → 19,53 ms (Rauschen), Median 4,21 → 4,07 ms; CPU/Aufgabe 3,92 → 3,84 ms.
- **Skalierbarkeit (Breite 1, Tokens):** n=2: 239,0 → 241,0; n=4: 574,0 → 493,0; n=8: 1.492,0 → 986,0; n=16: 4.448,0 → 1.979,0; n=32: 14.787,5 → 3.967,0 (−73,2 %). Wachstumsfaktor n=2→32: 61,9 (überlinear) → 16,5 bei Teilefaktor 16,0 (nahezu linear). Final: n=2 241, n=4 493, n=8 986, n=16 1.979, n=32 3.967 Tokens, alle 30 Läufe erfolgreich.
- **Parallelität (n=32, finaler Lauf):** Breite 1: 19,1 ms; Breite 4: 22,6 ms; Breite 8: 22,6 ms (voriger Lauf: 48,0 / 29,5 / 26,9 ms). Im Hauptbenchmark war Breite 4 mit 18,31 ms ähnlich schnell wie Breite 1 mit 17,90 ms (Faktor 1,02). Der Gewinn ist wegen schnellem Offline-Backend, SQLite-Schreibvorgängen, GIL und VM-Last begrenzt und zwischen Läufen instabil; bei echten LLMs mit hoher Netzwerklatenz ist mit größerem Effekt zu rechnen (ungetestet).
- **Iteration 5 — Plan-Reparatur (simuliertes Planerversagen, 16 Testaufgaben ohne Code):** ohne Replanung 0,0 % Erfolg, 70,00 Tokens/Aufgabe, 2,000 Modellaufrufe; mit `max_replans=2` 100,0 % Erfolg, Qualität 1,000, 449,69 Tokens/Aufgabe, 4,375 Modellaufrufe, 16 Reparaturen (`reclassify` 8, `split` 8). Jede Reparatur kostete einen zusätzlichen fehlgeschlagenen General-Aufruf; die Reparatur selbst benötigt keine Modellaufrufe. Rohdaten: `iteration5_experiments.json`.
- **Iteration 5 — Lehren-Gewichtung (kontrolliertes Speicherexperiment):** Hilfreiche Lehre (3/3 erfolgreiche Folgeversuche) vor schädlicher neuerer Lehre (0/4); schädliche Lehre pensioniert und auch nicht über das Fehlermuster ausgegeben; geschätzter Lehren-Prompt-Anteil 68 → 35 Tokens (−48,5 %). Wirkung auf echte Modellqualität nicht gemessen.

### 7.5 Zuverlässigkeit

- AgentLab: `pass^3 = 100 %`, Konsistenz 100 % über drei Wiederholungen; 0 Fehlerläufe.
- Einzelagent: 50 % `pass^3`, Konsistenz 100 % (scheitert deterministisch an allen Multi-Part-Aufgaben).
- Crash-Recovery, Pause/Resume mit Schritt-, Token-, Kosten- und Agentenbudget, Queue-Auto-Fortsetzung und parallele Threads sind durch Tests abgedeckt.
- Budgetreservierung: Ein paralleler 3-Worker-Task mit 1500-Token-Limit startete höchstens 2 Aufrufe (genutzte Tokens ≤ 1500), pausierte und schloss nach Resume mit 5000 Tokens ab; ein 50-Token-Budget pausierte vor dem ersten Aufruf mit 0 Tokens; ein 0,50-USD-Budget pausierte vor dem ersten Aufruf und lief nach Erhöhung auf 10 USD durch. Der LLM-Planer reserviert ebenfalls: 100-Token- bzw. 0,001-USD-Budget pausierten vor dem Planeraufruf (0 Aufrufe), Resume plante neu und schloss ab.
- Plan-Reparatur und Deckel: 16/16 Aufgaben mit falsch etikettiertem Plan repariert; `max_replans=0` reparierte nicht, `max_replans=1` reparierte genau einmal und brach dann kontrolliert ab; keine Endlosschleife.

### 7.6 Echte lokale LLM-Evaluation (Iteration 6, R-01)

**Aufbau:** `Qwen2.5-1.5B-Instruct` Q4_K_M über `llama-server` b13435, CPU, 2 Threads, Kontext 2048, 1 Slot, Temperatur 0,0, Seed `20261218`, 1 Wiederholung; 30 Aufgaben = 20 gehaltene Korpus-Testaufgaben + 10 neue Freitextaufgaben (`FT-1` bis `FT-10`) mit deterministischen Rubrics. `single` = ein Aufruf ohne Planner/Verifier/Retry; `agentlab` = nur echtes Modell (`include_offline=False`), Policy `explore={}`, `fixed_base`, `planner=auto`, `max_attempts=3`, `max_replans=2`, Breite 4. Echte `usage`-Tokens; lokale API-Kosten 0 USD (Strom/Hardware nicht gemessen).

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | Modellaufrufe/Aufgabe | Agenten/Aufgabe |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 36,7 % | 0,378 | 284,2 | 775,2 | 0,0 % | 2.569 / 1.884 | 1,00 | 1,00 |
| `agentlab` | 43,3 % | 0,517 | 1.387,2 | 3.201,3 | 13,3 % | 17.216 / 11.227 | 5,20 | 2,73 |

95-%-KI: `single` Erfolg 20,0–53,3 %, Tokens/Aufgabe 260,8–307,6; `agentlab` Erfolg 26,7–63,3 %, Tokens 1.019,2–1.741,4. Gesamttokens: 8.527 vs. 41.617. Vergleich: +6,7 Prozentpunkte Erfolg, +0,139 Qualität, Faktor 4,88 Tokens/Aufgabe, Faktor 4,13 Tokens/Erfolg, Faktor 6,70 Wanduhrzeit.

**Korpus vs. Freitext:** Korpus-Test (20): `single` 15,0 % / Qualität 0,167 / 314,9 Tokens; `agentlab` 30,0 % / 0,425 / 1.716,4 Tokens. Freitext (10): `single` 80,0 % / 0,800 / 223,0 Tokens; `agentlab` 70,0 % / 0,700 / 728,9 Tokens. Kategorien: `code` beide 75,0 % (T-C3 scheiterte an `print`-Demoaufrufen); `multi_part` beide 0 % Erfolg (`single` Qualität 0,033, `agentlab` 0,250; 4 Aufgaben `failed`); `single_part` `single` 0 %, `agentlab` 50,0 %; `freetext` `single` 80,0 %, `agentlab` 70,0 %.

**Deutung:** AgentLab verbessert den Korpus deutlich, weil Verifier-Feedback Format- und Rechenfehler teilweise korrigiert; der Gewinn ist aber wegen der kleinen Stichprobe und überlappender Intervalle nicht signifikant. Auf Freitext schadet der zusätzliche Planer-/Eskalationsaufwand eher (FT-7 wurde zu `part4=Yes` zerlegt, FT-8 per Eskalation falsch mit `240` beantwortet). 28 Reparaturen waren alle `escalate_general`; wegen des Nicht-Leer-Verifiers galten teils falsche/falsch formatierte Antworten intern als verifiziert (z. B. T-S1, T-S4). Vollständige Fehleranalyse: [BENCHMARKS_ONLINE.md](BENCHMARKS_ONLINE.md).

**T-C3-Recheck nach der `print`-Freigabe (Iteration 8, `benchmarks/results/t_c3_recheck.json`):** Qwen2.5-1.5B-Instruct, Temperatur 0,0, Seed 20261218, 1 Wiederholung, nur T-C3. `single`: `code checks 3/4`, Qualität 0,75, 392 Tokens, 1 Aufruf, 10.092 ms. `agentlab`: `code checks 1/4`, Qualität 0,25, 1.738 Tokens, 4 Aufrufe, 2 Agenten, 1 `escalate_general`, 23.597 ms. Beide endeten `completed` ohne Fehler; die Sandbox blockiert `print` nicht mehr. Die verbleibenden Fehler sind Logikfehler im Modellcode (`re.sub(r'\W', '-', ...)` erzeugt doppelte Bindestriche; `'-'.join(text.lower().split())` ersetzt Leerzeichen statt Nicht-Alphanumerik). T-C3 bleibt damit für dieses Modell erfolglos, aber aus inhaltlichem Grund.

### 7.7 Gehärtete Sandbox mit Seccomp-BPF (Iteration 9/10, R-02)

**Aufbau:** Auf der VM waren AppArmor (Kernel-Modul `Y`, aber kein `apparmor_parser`, Profil `unconfined`), cgroups (cgroup v2 eingehängt, eigenes delegiertes Verzeichnis nicht beschreibbar; `mount -t cgroup2` im User-Namespace `permission denied`) und Container (`docker`, `podman`, `bwrap`, `runc`, `systemd-run`, `firejail` fehlen) nicht nutzbar. Deshalb wurde die Namespace-Sandbox in Iteration 9 um einen Seccomp-BPF-Filter per `prctl` erweitert und in Iteration 10 nach einem Review um Datei-Metadaten-Syscalls ergänzt. Die Harness installiert ihn vor dem eigenen Code: x86_64 269 BPF-Befehle mit 127 gesperrten Syscall-Namen + Schreibflag-Prüfung (`open`/`openat`); aarch64 225 Befehle mit 108 gesperrten Namen + `openat`-Prüfung (ungetestet). Gesperrte Aufrufe und `open`/`openat` mit Schreibflags (`0x643`) liefern `EPERM`; Lesen bleibt erlaubt. `auto`/`strict` verlangen Namespace und Seccomp, sonst Prozess-Fallback bzw. Verweigerung.

**Review-Befund (Iteration 10, E-24):** Eine Probe zeigte, dass `fchmodat2` (452), die xattr-Familie (`setxattr`, `lsetxattr`, `fsetxattr`, `removexattr`, `lremovexattr`, `fremovexattr`) und auf x86_64 `utime`/`utimes`/`futimesat` nicht vom Filter blockiert wurden; sie scheiterten nur am read-only Mount mit `EROFS` (30) statt `EPERM` (1). Die Doku behauptete aber, Dateiänderungen seien per Seccomp blockiert. Zehn Namen (x86_64) bzw. sieben (aarch64) wurden ergänzt; alle Syscall-Nummern stimmen mit den System-Headern überein. Die Tests prüfen jetzt zusätzlich `O_RDONLY|O_TRUNC`, `openat` `O_RDWR`, `O_APPEND|O_CREAT`, `unlink` (auf nicht existierende Datei → `EPERM` statt `ENOENT`), `setxattr`, `fchmodat2` und `utime` (x86_64) → `blocked:1`; Lesen bleibt erlaubt. Außerdem korrigierte die Iteration Doku-Widersprüche (EPERM-Formulierung, Archivpfade, aarch64-Zählung, 117/249 → 127/269) und härtete `scripts/measure_sandbox.py` (Overhead nur bei aktivem Namespace+Seccomp).

**Escape-Probe (`benchmarks/results/sandbox_overhead.json`, `platform_capabilities` und Probe-Felder):** Namespace-Schicht allein (`seccomp=False`): Root-Schreiben `blocked:30` (`EROFS`), Netz `blocked:101` (`ENETUNREACH`), `/tmp` beschreibbar, UID 0, PID 1. Volle Sandbox: `Seccomp: 2`, `Seccomp_filters: 1`; Root-Schreiben, Netz, `/tmp`-Schreiben, `fork` jeweils `blocked:1` (`EPERM`); Lesen erlaubt; UID 0, PID 1. Tests: 141/141 (13,261 s), 2 neue Sicherheitstests (Seccomp-Blockade; Fallback ohne Seccomp per Mock), in Iteration 10 um Datei-Metadaten-Prüfungen erweitert.

**Latenz (`slugify`-Check, 15 Wiederholungen, Linux 7.0.0-38-generic, Python 3.12.3, 4 CPUs, 2026-12-20T13:23:45Z):**

| Modus | Aktive Isolation | Median (ms) | Mittel (ms) | Min–Max (ms) | Checks |
|---|---|---:|---:|---:|---:|
| `off` | Prozess | 67,40 | 67,40 | 64,52–74,06 | 1/1 |
| `auto` | Namespace+Seccomp | 74,74 | 74,83 | 73,90–75,88 | 1/1 |
| `strict` | Namespace+Seccomp | 75,03 | 75,56 | 74,30–80,54 | 1/1 |

Overhead `auto` vs. `off`: Median +7,34 ms (Faktor 1,109), Mittel +7,43 ms. Ein erster Lauf (13:21:25Z) hatte einen VM-Ausreißer bei `auto` (126,05 ms); gespeichert ist der zweite Lauf. Archiviert: Iteration 9 `sandbox_overhead_iteration9.json` (62,60 → 75,76 ms, +13,16 ms, Faktor 1,210; 117 Namen, 249 Befehle) und Iteration 7 `sandbox_overhead_iteration7.json` (75,36 → 95,36 ms, +20,00 ms). Absolute Unterschiede zwischen Läufen entstehen durch VM-Last und Cache; die Differenz zwischen Iteration 9 und 10 ist kein Effekt der 20 zusätzlichen Befehle.

**Offline-Benchmark mit aktiver Seccomp-Sandbox (Iteration 10, `benchmarks/results/benchmark.json`, `BENCHMARKS.md`, 240 Records):** `single` 50,0 % / Qualität 0,500 / 95,25 Tokens (Latenz 0,17 / 0,10 ms); `agentlab_v0` 100,0 % / 1,000 / 393,52 Tokens (21,37 / 3,73 ms); `agentlab` 100,0 % / 1,000 / 301,90 Tokens (18,31 / 3,65 ms); `agentlab_serial` 100,0 % / 1,000 / 301,90 Tokens (17,90 / 3,13 ms). Kategorien `agentlab`: `code` 100 % / 322,8, `multi_part` 100 % / 412,6, `single_part` 100 % / 103,5; mittlere Code-Latenz 79,83 ms (Iteration 7: 101,9 ms). Erfolg, Qualität und Tokens der festen Policy sind identisch zu Iteration 7; `agentlab_v0` hat 393,52 statt 392,35 Tokens (bekannte UCB-Schwankung). Die niedrigeren Latenzen gegenüber Iteration 7 sind VM-Last und kein Effekt der Sandbox. Evolution: Dev-Tokens 373,38 → 280,12, aktive Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` unverändert, 6 Kandidaten, 2 Adoptionen; Skalierbarkeit 30/30 Läufe erfolgreich.

**Deutung:** Die Sandbox hat eine echte Kernel-Syscall-Grenze zusätzlich zu Namespaces und AST-Allowlist, ohne neue Abhängigkeit; der Review schloss die Lücke bei Datei-Metadaten und der Offline-Benchmark bestätigt die Kompatibilität mit aktiver Sandbox. Offen bleiben AppArmor, cgroups, Container, Kernel-Härtung und die Lesbarkeit aller Dateien; der Seccomp-Filter prüft keine Pfade, und der Prozess-Fallback enthält keinen Filter.

---

## 8. Fehleranalyse und bekannte Schwachstellen

**Während der Entwicklung gefunden und behoben:** 26 protokollierte Punkte in [ERRORS.md](ERRORS.md), darunter Zyklusprüfung, Blattberechnung im LLM-Planer, Prompt-Formatierung, CLI-Argumentfehler, zu strenge Sandbox-Regel, inkonsistente Slug-Semantik, falsche Testannahmen, HTTP-Socket-Leak, Planlimit für breite DAGs, UCB-Testverhalten, weiches Tokenbudget (E-15), instabiler Evolutions-Gate (E-16), doppelte Lehren (E-17), nicht reserviertes Planerbudget und eingabenlose LLM-Teilschritte (E-18), Rückkehr einer pensionierten Lehre über das Fehlermuster (E-19), Code-Fences (E-20), zu dichter Single-Format-Hinweis (E-21), Fehlklassifikation/Überzerlegung durch den LLM-Planer (E-22, teilweise gemildert) blockierte `print`-Demoaufrufe (E-23, in Iteration 8 behoben) und nicht per Seccomp blockierte Datei-Metadaten-Syscalls (E-24, in Iteration 10 behoben) sowie die Kollision zwischen Job-Deduplizierung und automatischer Resume-Einreihung (E-25, in Iteration 11 behoben) und ein Tippfehler in der neuen `queue retry`-Ausgabe (E-26, in Iteration 12 behoben).

**Bekannte Schwachstellen (offen):**

1. **Online nur kleines Modell, eine Wiederholung:** Die echte LLM-Messung nutzt `Qwen2.5-1.5B-Instruct` (Q4_K_M, CPU), 30 Aufgaben und eine greedy Wiederholung; die Konfidenzintervalle überlappen. Kein gehostetes/Frontier-Modell getestet. `general` hat nur eine Nicht-Leer-Verifikation; `escalate_general` kann falsche Antworten als verifiziert markieren. Auf Freitext war AgentLab schlechter (70 % vs. 80 %). Der T-C3-Recheck zeigt: `print` blockiert nicht mehr, aber die Modelllösungen scheitern weiter an eigenen Logikfehlern (3/4 bzw. 1/4 Checks).
2. **Namespace+Seccomp-Sandbox statt Container:** Standardmäßig schützen unprivilegierte User-, Mount-, Netz- und PID-Namespaces (Root read-only, 8-MiB-tmpfs `/tmp`, kein Netz) plus Seccomp-BPF (`EPERM` für Sockets, Prozesse/`exec`, Schreib-`open`, Datei-Metadaten, viele Kernel-Schnittstellen; Lesen erlaubt) mit Fallback auf Prozessisolation. Es gibt aber kein AppArmor, keine cgroups, keinen Container und keine Härtung gegen Kernel-Lücken; alle Dateien bleiben lesbar, Host-Speicher/CPU/PIDs haben kein cgroup-Limit, und der Prozess-Fallback hat keinen Seccomp-Filter. Für feindlichen Modellcode bleibt ein Container oder eine VM nötig.
3. **Latenzrauschen:** Gepaarte Mehrfachmessung macht den Evolutions-Gate über 5 Seeds stabil, beseitigt das Rauschen aber nicht. Auf der geteilten VM schwankten vollständige Benchmarks mit identischer Policy und identischen Tokens um ca. 12 % bei der mittleren Latenz. Latenzvergleiche zwischen Systemen sind daher wenig belastbar; Tokens, Erfolgsquote und Qualität sind stabil.
4. **Kleine Stichprobe:** 20 Testaufgaben, 3 Wiederholungen; 95-%-Bootstrap-Konfidenzintervalle zeigen die Breite (z. B. `agentlab` Tokens 239,8–361,6), ersetzen aber keine Signifikanztests; die Erfolgsquote ist bei 100 % gesättigt.
5. **Budgetgrenzen mit Restlücken:** Worker- und LLM-Planeraufrufe reservieren Tokens und Worst-Case-Kosten vor dem Start; laufende Aufrufe werden nicht abgebrochen. Online werden echte `usage`-Tokens gemessen und berichtet; die Reservierung nutzt weiterhin eine Schätzung plus `max_output_tokens` und kann bei knappem Budget konservativ früh pausieren. Kalibrierung an echte Provider-Usage, Tages-/Projektlimits und kostenpflichtige Anbieter fehlen.
6. **Latenzvergleich verzerrt:** Mittlere Latenz wird von Code-Sandbox-Läufen dominiert; der Einzelagent führt keine Checks aus.
7. **Gedächtnisrelevanz teilweise belegt:** Lehren sind dedupliziert, nach gemessenem Nutzen sortiert und werden bei wiederholtem Misserfolg pensioniert; der Übertragungsgewinn auf echte Modellqualität und zeitliche Abwertung sind nicht gemessen.
8. **Replanung begrenzt:** Die deterministische Reparatur ist auf höchstens 8 Runden begrenzt und wurde online 28-mal ausgelöst, ausschließlich als `escalate_general` (`reclassify`/`split` nicht ausgelöst). Sie erkennt keine echten inhaltlichen Sackgassen eines LLM-Plans; `general` bleibt ohne Orakelprüfer.
9. **UCB unter Parallelität:** `agentlab_v0` (UCB, Code-Exploration `k=2`) schwankte zwischen Einzelläufen um ca. 0,4 % bei Tokens, weil parallele Worker den gemeinsamen Prompt-Statistikstand in wechselnder Reihenfolge aktualisieren; die evolvierte Policy `fixed_base` ist deterministisch.
10. **Ein-Prozess-Annahme:** SQLite/Locking ist für viele Threads in einem Prozess getestet, nicht für mehrere schreibende Prozesse.
11. **Paketierung:** Wheel-Build verifiziert; Editable-Install in dieser VM nicht end-to-end geprüft.
12. **Selbstoptimierung begrenzt:** Verbessert werden Policy-Daten (Exploration, Prompt-Strategie), nicht Quellcode oder Planungsalgorithmen. Die Kandidatenbibliothek ist klein und offline-spezifisch.

---

## 9. Empfehlungen für die weitere Entwicklung

Priorisierte Roadmap mit Akzeptanzkriterien: [ROADMAP.md](ROADMAP.md). Kurzfassung:

1. **R-01 Rest / R-04:** Größere oder gehostete Modelle, ≥ 3 Wiederholungen und ≥ 100 leakage-geprüfte Aufgaben evaluieren; Varianz über ≥ 5 Seeds; `general` inhaltlich prüfen (deterministische Rubric/Testfälle).
2. **R-02 Rest:** AppArmor, cgroups oder einen Container ergänzen; Seccomp-BPF ist in Iteration 9 umgesetzt und in Iteration 10 geprüft und mit dem Offline-Benchmark gemessen.
3. **R-05/R-06:** UCB-Prompt-Optimierung und Lehren-Übertragungsgewinn mit stochastischen Modellen messen; zeitliche Abwertung und optionale Embedding-Suche prüfen; LLM-Planer gegen Überzerlegung härten.
4. **R-07 Teil 2/R-08/R-09:** Hierarchische Replanung mit echtem LLM, Multi-Prozess-Betrieb mit Leases/Idempotenz, Dauerbetriebs-Dienst.
5. **R-10 Teil 3/R-11:** Budgetreservierung an echte Usage kalibrieren, Tages-/Projekt-Kostenlimits; isolierte Patch-Pipeline für Quellcode-Verbesserungen mit Tests und Freigabe.

Erledigt in Iteration 3–11: R-01 Teil 1 (echte lokale LLM-Evaluation mit 30 Aufgaben, echten Usage-Tokens, Latenz und Kosten), R-02 Teil 1 (Namespace-Sandbox mit read-only Root, keinem Netz, PID-Namespace und Fallback), `print`-Regel (abgefangene Ausgabe, Iteration 8) und Seccomp-BPF (Iteration 9, Review und Offline-Benchmark mit Sandbox in Iteration 10), R-03 (gepaarter Gate, 5/5 stabile Endpolicy), R-04 Teil 1 (Bootstrap-Intervalle), R-06 Teile 1–2 (Deduplizierung, Nutzungsgewichtung und Pensionierung), R-07 Teil 1 (deterministische Plan-Reparatur), R-10 Teile 1–2 (Reservierung für Worker und LLM-Planer), R-08 (Multi-Prozess-Queue mit Leases, Crash-Recovery und Idempotenz, Iteration 11).

---

## 10. Checkpoint und Fortsetzung

- **Repository:** `main`-Basis, Arbeitsbranch `freebuff/bf7df2327b0d6c551b520f81`; Zwischenstände per Git. Kein Push in ein Remote wurde durchgeführt.
- **Fortsetzungsanleitung:** [PROGRESS.md](PROGRESS.md) (Abschnitt „Wiederaufnahme nach Unterbrechung“), [ROADMAP.md](ROADMAP.md) („Checkpoint-Anweisungen“).
- **Keine laufenden Prozesse/Jobs** im Projekt-Home; Benchmarks nutzten temporäre Verzeichnisse. Der lokale Modellserver wurde nach der Messung beendet; Modell und Binärdatei liegen ignoriert unter `.llm/`.
- **Reproduktion des finalen Stands:**

```bash
python3 -m unittest discover -s tests
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
python3 scripts/measure_sandbox.py   # schreibt benchmarks/results/sandbox_overhead.json
# Online (Server vorher starten, siehe Abschnitt 5.5):
python3 -m agentlab benchmark-online --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5-1.5b-instruct --repeats 1 --seed 20261218 \
  --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md
python3 scripts/build_report.py   # erzeugt SOURCE_CODE.md neu
```

- **Falls die Umgebung zeitlich begrenzt ist:** Die Gedächtnisdateien (`MISSION.md`, `ARCHITECTURE.md`, `PROGRESS.md`, `EXPERIMENTS.md`, `BENCHMARKS.md`, `KNOWLEDGE.md`, `ERRORS.md`, `ROADMAP.md`) plus Git-Historie und Rohdaten genügen zur Wiederaufnahme ohne Wissensverlust. Bei pausierten AgentLab-Aufgaben: `agentlab status`, dann `agentlab resume <id> --max-steps 20`; bei Budgetpausen Limit erhöhen.

---

## 11. Artefakte und Quellcode

**Automatisch erzeugte Quellcode-Anlage:** [SOURCE_CODE.md](SOURCE_CODE.md) enthält den **gesamten** Quelltext von `agentlab/`, `tests/`, `scripts/*.py`, `pyproject.toml` und `README.md` mit Dateiübersicht, Zeilenzahl und SHA-256-Prüfsummen. Sie wird mit `python3 scripts/build_report.py` aus den Dateien erzeugt; es gibt keine manuellen Auslassungen.

| Artefakt | Pfad |
|---|---|
| Paket | `agentlab/` (23 Module) |
| Tests | `tests/` (16 Dateien, 303 Projekttests) |
| Build-/Report-Skripte | `scripts/build_report.py`, `scripts/experiment_iteration5.py`, `scripts/measure_sandbox.py`, `scripts/experiment_iteration11.py` |
| Finaler Offline-Benchmark (JSON, 240 Records, Iteration 10) | `benchmarks/results/benchmark.json` |
| Sandbox-Messung (JSON, Iteration 10) | `benchmarks/results/sandbox_overhead.json` |
| Archiv Sandbox-Messung (JSON, Iteration 9) | `benchmarks/results/sandbox_overhead_iteration9.json` |
| Archiv Sandbox-Messung (JSON, Iteration 7) | `benchmarks/results/sandbox_overhead_iteration7.json` |
| Online-Benchmark (JSON, 60 Records) | `benchmarks/results/benchmark_online.json` |
| T-C3-Recheck (JSON, 2 Records, Iteration 8) | `benchmarks/results/t_c3_recheck.json` |
| Multi-Prozess-Experiment (JSON, Iteration 11) | `benchmarks/results/iteration11_multiprocess.json` |
| Iterations-5-Experimente (JSON) | `benchmarks/results/iteration5_experiments.json` |
| Archiv Iteration 1–4 (JSON) | `benchmarks/results/benchmark_iteration1.json` bis `benchmark_iteration4.json` |
| Evolutions-Stabilität (JSON) | `benchmarks/results/evolution_stability.json`, `evolution_stability_v1_unpaired.json`, `evolution_stability_v2_paired_median.json` |
| Benchmark-Berichte | `BENCHMARKS.md`, `BENCHMARKS_ONLINE.md` |
| Mission / Architektur | `MISSION.md`, `ARCHITECTURE.md` |
| Ausbauplan | `IDEAS_100.md` |
| Fortschritt / Experimente | `PROGRESS.md`, `EXPERIMENTS.md` |
| Wissen / Fehler / Roadmap | `KNOWLEDGE.md`, `ERRORS.md`, `ROADMAP.md` |
| Einführung | `README.md` |
| Lizenz | `LICENSE` (MIT) |

**Schlussbemerkung:** AgentLab liefert einen belastbaren, getesteten und messbar verbesserten Kern für verifizierte Multi-Agenten-Koordination. Mit `Qwen2.5-1.5B-Instruct` wurde der Ansatz erstmals über den OpenAI-kompatiblen Adapter end-to-end gemessen: leichte Gewinne bei Erfolg und Qualität auf dem Korpus, aber deutlicher Mehraufwand und Schwächen auf Freitext. Der größte offene Wert liegt in größeren Modellen/Stichproben, einem inhaltlichen `general`-Prüfer und gehärteter Isolation; alles ist klar priorisiert und nicht durch Behauptungen ersetzt.
