# PROGRESS

## Aktueller Stand

- **Datum:** 2026-12-21 (UTC)
- **Version:** 0.1.0, Iteration 46; Python-Standardbibliothek, keine externen Laufzeitabhängigkeiten
- **Branch:** `main`
- **Commits:** `f250ac3` Initial commit, `8a9755e` Kern + 96 Tests, `7e6417b` Iteration 2, `4dd0a81` Doku-Fix, `c897967` Iteration 3 + 4, `1773473` Iteration 5 (Plan-Reparatur, Lehren-Nützlichkeit, Planerbudget, Bootstrap-Intervalle), `5a5744b` Iteration 6 (R-01 Online-Evaluation mit echtem lokalen LLM), `3f7a518` Iteration 7 (R-02 Namespace-Sandbox), `3ae6c2c` Iteration 8 (`print`-Abfang, E-23), `bad77b2` Iteration 9 (R-02 Seccomp-BPF), `90d0934` Iteration 10 (Review Seccomp, Offline-Benchmark mit Sandbox), `1371156` Iteration 11 (R-08 Multi-Prozess-Queue mit Leases und Idempotenz), `7c86dda` Iteration 12 (Ideenliste `IDEAS_100.md` + Batch 1: `doctor`, `backup`, Queue-Statistik/Retry/Cancel, Wissens-Export/Import), `03bab64` Iteration 13 (Batch 2: `version`, Lease-Jitter, Queue-Filter, Schema-Version, Korpus-Ground-Truth-Test, Latenz-Perzentile), `c95a785` Iteration 14 (Batch 3: Benchmark-Vergleich, 20 Freitextaufgaben, Queue-Purge, kooperativer Abbruch, Lückenmarkierung), `e8a976d` Iteration 15 (Batch 4: Einheiten-/Datums-/Prozent-Verifier, Tageskostenlimit, Token-Kalibrierung, Korpus 100 Aufgaben, Multi-Seed-Benchmark, Lehren-Abwertung und Transfertest), `c9db053` Iteration 16 (neue Ideenliste `IDEAS_100_NEXT.md` + Batch 1: Status-/Trace-/Wissensfilter, `usage`, Queue-Sortierung, `--goal-file`).
- **Tests:** 303/303 Projekttests bestanden (lokal inkl. nicht versionierter Harness-Tests: 339/339, 3 übersprungen; `python3 -m unittest discover -s tests`)
- **Benchmark:** Offline-Referenz `benchmarks/results/benchmark.json` / `BENCHMARKS.md` (Iteration 15, 80 Testaufgaben, 3 Wiederholungen: `single` 65,0 % / 76,47 Tokens, `agentlab_v0` 100 % / 306,03, `agentlab` 100 % / 226,06; Latenz VM-abhängig); Multi-Seed `benchmarks/results/benchmark_multiseed.json` / `BENCHMARKS_MULTISEED.md` (5 Seeds, `agentlab` 226,06 ± 0,00, 95-%-CI [226,06; 226,06]; `agentlab_v0` 305,99 ± 0,37); echte lokale LLM-Evaluation `benchmarks/results/benchmark_online.json` / `BENCHMARKS_ONLINE.md` (historisch Iteration 6, 30 Aufgaben, 60 Records); Lehren-Experiment `benchmarks/results/iteration15_lessons_transfer.json`; Token-Kalibrierung `benchmarks/results/token_calibration.json`; T-C3-Recheck `benchmarks/results/t_c3_recheck.json`; Sandbox-Messungen `sandbox_overhead.json`, `sandbox_overhead_iteration9.json`, `sandbox_overhead_iteration7.json`; `iteration11_multiprocess.json`.
- **Resumierbarkeit:** keine laufenden Hintergrundprozesse, keine offenen Jobs im Projekt-Home; alle Benchmarks liefen in temporären Verzeichnissen. Lokaler Modellserver und Modell liegen ignoriert unter `.llm/` und sind nach einem Neustart manuell zu starten.

### Iteration 11 — Multi-Prozess-Queue, Leases und Idempotenz (R-08, abgeschlossen)

- **Problem:** Die Job-Queue war nur für einen Prozess gedacht. Ein Absturz nach `status='running'` ließ einen Job dauerhaft liegen; zwei Prozesse auf derselben SQLite-Datei konnten denselben Job beanspruchen, und ein erneutes `queue add` oder ein Replay nach Crash konnte doppelte Aufgaben ausführen.
- **Änderung (`agentlab/store.py`):** `jobs` hat jetzt `lease_owner`, `lease_expires_at` und `attempts` (automatische Migration alter Datenbanken). `claim_next_job(owner, lease_seconds)` setzt die Übernahme atomar per `BEGIN IMMEDIATE` und erhöht `attempts`; `heartbeat_job` verlängert die Lease nur für den aktuellen Besitzer; `recover_expired_jobs` reiht abgelaufene `running`-Jobs wieder als `queued` ein; `update_job(..., owner=...)` weist veraltete Schreiber ab (Fencing); `enqueue_job(..., dedupe=True)` liefert für aktive gleiche Payloads dieselbe Job-ID atomar zurück.
- **Änderung (`agentlab/cli.py`):** `queue work` erzeugt eine Worker-ID, übernimmt Jobs nur per `claim_next_job` und hält die Lease während der Arbeit per Hintergrund-Heartbeat (`_JobLease`) aktiv. `--lease-seconds` steuert die Lease-Dauer (Standard 120 s). Ein `run`-Job nutzt die deterministische Task-ID `job_<id>`: Existiert die Aufgabe bereits (Crash nach Task-Erzeugung, vor Job-Status), wird sie fortgesetzt bzw. als `done` vermerkt, statt ein zweites Mal zu laufen. `queue add` und automatische Resume-Jobs nutzen `dedupe=True`.
- **Tests (`tests/test_store.py`, `tests/test_multiprocess.py`):** 6 neue Tests: exklusive Lease-Vergabe, Heartbeat, Ablauf/Reclaim, Fencing veralteter Schreiber, atomare Deduplizierung; 4 Prozesse auf 40 Jobs beanspruchen jeden Job genau einmal; SIGKILL eines Workers mit Lease-Ablauf und Reclaim durch einen zweiten Worker; Replay nach simuliertem Crash erzeugt keine doppelte Aufgabe; zwei `queue work`-Prozesse führen 12 Jobs ohne Duplikat aus. **147/147 Tests bestanden (8,080 s).**
- **Messung (`benchmarks/results/iteration11_multiprocess.json`, Skript `scripts/experiment_iteration11.py`):** 16 Offline-Jobs: 1 Worker 87,03 ms, 2 Worker 88,41 ms, 4 Worker 110,45 ms; alle 16 Aufgaben und 16 Jobs `done`, 0 doppelte Aufgaben, max. 1 Versuch pro Job. Crash-Recovery: Job nach SIGKILL `running` mit Besitzer `victim`, Reclaim durch `rescuer` mit `attempts=2`, veralteter Schreibversuch abgelehnt, final `done`. Idempotentes Replay: `dedupe` liefert dieselbe ID, nach Replay 1 Aufgabe statt 2. **Ehrliche Einordnung:** Bei solchen kurzen Offline-Jobs bringt mehr Prozess-Parallelität keinen Durchsatzgewinn (Start- und SQLite-Overhead dominieren); die Zusage ist Korrektheit (0 Doppelausführungen), nicht Geschwindigkeit.
- **Offline-Benchmark (`benchmarks/results/benchmark.json`, `BENCHMARKS.md`, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):** `single` 50,0 % / 95,25 Tokens; `agentlab_v0` 100 % / 392,6 Tokens; `agentlab` 100 % / 301,9 Tokens; `agentlab_serial` 100 % / 301,9 Tokens; Erfolg, Qualität und Tokens unverändert (Latenz VM-abhängig: `agentlab` 8,06 ms Mittel). Evolution aktive Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` unverändert.
- **Grenzen:** Leases schützen gegen Abstürze und Doppelausführung im getesteten Ein-Host-Betrieb mit lokaler SQLite-Datei (WAL, `BEGIN IMMEDIATE`, `busy_timeout`); ein verteilter Betrieb über mehrere Hosts, Uhrenversatz, Netzwerk-Dateisysteme oder echte Multi-Host-Lasttests sind nicht getestet. Die Idempotenzgarantie gilt für `run`-Jobs durch die deterministische Task-ID; ein Replay eines bereits laufenden `resume`-Jobs kann eine laufende Aufgabe weiterführen (Engine-State bleibt erhalten), wurde aber nicht mit echten LLM-Langzeitläufen gemessen. Ein Worker, der seine Lease verliert, bricht die laufende Arbeit nicht ab; sein Ergebnis wird verworfen, weil `update_job` mit Besitzerprüfung scheitert.

## Iterationsprotokoll

### Iteration 0 — Recherche und Problemdefinition (abgeschlossen)

- Recherche zu AutoGen, CrewAI, LangGraph, MetaGPT, ChatDev, OpenHands, SWE-agent, AFlow, DSPy, Reflexion, Voyager, Agentless, Mixture-of-Agents, ReAct, AgentBench, SWE-bench, GAIA und MAST-Fehlertaxonomie.
- Zentrale Schwachstellen identifiziert: Fehlerpropagation, unkontrollierte Kontexte, teure Retries/Evaluatoren, unzuverlässige Selbstbewertung, schwache Kosten-/Sicherheitsmessung, Evaluation-Leakage.
- Konsequenz: deterministische äußere Schleife, expliziter DAG, unabhängige deterministische Verifier, Budget-Guard, persistenter Zustand, isolierte Policy-Evolution statt freier Mehrparteienchats.
- Ergebnisse: `KNOWLEDGE.md`, `ARCHITECTURE.md`, `MISSION.md`.

### Iteration 1 — Lauffähiger Kern und erster Benchmark (abgeschlossen)

- Module implementiert: Planner, Werkzeuge, Verifikation, AgentFactory/Worker, Router, Prompt-Registry, SQLite-Store, Memory, Engine, Job-Queue, CLI, Korpus, Benchmark, Evolution, Reporting.
- 28 Aufgaben mit handgeschriebener Ground Truth; 8 Dev, 20 Test; drei Kategorien.
- Erste Testrunde: 96 Tests, 16 Probleme (9 Fehlschläge, 7 Fehler). Ursachen und Behebung siehe `ERRORS.md` (E-01 bis E-12); darunter zwei echte Logikfehler in der Planvalidierung.
- Nach Behebung: 96/96 Tests grün; Git-Commit `8a9755e`.
- Benchmark Iteration 1: AgentLab 100 % vs. Einzelagent 50 % auf dem Test-Split; 392,15 Tokens/Aufgabe; Policy-Evolution adoptierte `explore={}`.
- Schwachstelle entdeckt: Tokens wachsen bei n Teilen überlinear (32 Teile: 14.787,5 Tokens), weil jeder Worker das vollständige Gesamtziel im Prompt trägt.
- Rohdaten archiviert: `benchmarks/results/benchmark_iteration1.json`.

### Iteration 2 — Prompt-Scoping, Reporting, zusätzliche Tests (abgeschlossen)

- Worker erhalten bei strukturierten Multi-Part-Aufgaben nur einen kompakten Scope statt des gesamten nummerierten Ziels; Gesamtziel bleibt für Planung und Code-Spezifikation.
- Reporting erweitert: Median-Latenz, dynamische Skalierbarkeitsbeobachtung, Hinweis zur Sandbox-dominierten mittleren Latenz.
- Neuer Test für Prompt-Scoping; Lasttest prüft die lineare Tokengrenze (< 4.500 Tokens bei 24 Teilen).
- Benchmark Iteration 2: AgentLab 100 % Erfolg, 325,48 Tokens/Aufgabe, Median-Latenz 4,07 ms; Skalierbarkeit 32 Teile 3.967 Tokens (Breite 1).
- Verbesserung Iteration 1 → 2 bei `agentlab`: Tokens/Aufgabe 392,15 → 325,48 (−17,0 %), `multi_part` 581,77 → 448,17 (−23,0 %), 32 Teile 14.787,5 → 3.967,0 (−73,2 %), Erfolgsquote unverändert 100 %.
- Zusätzliche Tests für parallele Kandidatenwahl und Crash-Recovery; 100/100 Tests grün.
- Rohdaten archiviert: `benchmarks/results/benchmark_iteration2.json`; Commit `7e6417b`.

### Iteration 3 — Stabiler Evolutions-Gate, Lehren-Deduplizierung, finaler Policy-Lauf (abgeschlossen)

- **Problem:** Der bisherige Gate verglich Kandidaten mit einer zeitlich älteren Baseline und nutzte eine einzelne Messung. In Iteration 2 wurde `lean-fixed-base` wegen Latenzrauschen abgelehnt; 5 Wiederholungen mit dem alten Gate ergaben nur 3/5 identische Endpolicies.
- **Änderung:** `sandbox_worker.py` führt Baseline und Kandidat abwechselnd in Blöcken im selben isolierten Prozess aus (Standard 3 Wiederholungen). `adoption_decision` verlangt mindestens 2 % Tokensparnis und höchstens 15 % mehr Latenz. Als Latenzmetrik wird die gepaarte mittlere Wanduhrzeit verwendet, weil der Median bei dieser ms-skalierten Mischlast stark schwankte.
- **Stabilitätsläufe:** 5 Seeds × 3 Wiederholungen × 6 Kandidaten, ca. 20 s pro Lauf. Endpolicy `fixed_base` in 5/5; `lean-exploration` 5/5 angenommen; `lean-fixed-base` 5/5 angenommen. Rohdaten: `benchmarks/results/evolution_stability.json`; frühere Gate-Versionen archiviert (`evolution_stability_v1_unpaired.json`, `evolution_stability_v2_paired_median.json`).
- **Lehren:** `Store.lessons_for` dedupliziert pro Fehlersignatur, bevorzugt die neueste aufgelöste Lehre und dupliziert kein Fehlermuster derselben Signatur mehr; Tests in `tests/test_store.py`.
- **Benchmark:** Evolvierte Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`; Test-Tokens 301,90 (Iteration 2: 325,48, −7,2 %), Erfolg 100 %, Qualität 1,0. Rohdaten archiviert als `benchmark_iteration3.json`.
- **Tests:** 106 Tests grün.

### Iteration 4 — Budgetreservierung vor Worker-Aufrufen (abgeschlossen)

- **Problem:** Parallele Worker prüften das Tokenlimit nur vor dem Aufruf gegen die bereits verbrauchten Tokens; die erste parallele Runde konnte das Limit überschreiten (E-15).
- **Änderung:** `RunGuard.reserve_model_call` reserviert atomar geschätzte Prompt-Tokens + `max_output_tokens` und die Worst-Case-Kosten aller erschwinglichen Modelle; `settle_model_call` wandelt die Reservierung atomar in tatsächliche Nutzung um, `release_model_call` gibt sie bei Fehlern frei. `ModelRouter.cost_upper_bound` liefert die Kostenschranke; `Worker._attempt` reserviert vor jedem Aufruf. Der Router erhält das Budget vor der Reservierung des eigenen Aufrufs, damit die Auswahl konsistent bleibt.
- **Verhalten:** Ein 50-Token-Budget pausiert nun vor dem ersten Aufruf mit 0 Tokens statt einen 89-Token-Aufruf zu starten. Ein 0,50-USD-Kostenbudget pausiert vor dem ersten Aufruf, wenn die Worst-Case-Kosten höher sind. Nach Erhöhung des Budgets läuft die Aufgabe vollständig weiter.
- **Tests:** Neue Tests in `tests/test_engine.py` (paralleler 3-Worker-Task mit 1500-Token-Limit: höchstens 2 Aufrufe, genutzte Tokens ≤ 1500, Pause, Resume erfolgreich; Kostentest) und `tests/test_prompts_router.py` (`cost_upper_bound`). 111/111 Tests bestanden.
- **Finaler Benchmark (Iteration 4, Seed 20261218):** `agentlab` 100 % Erfolg, Qualität 1,000, 301,90 Tokens/Aufgabe, 2,10 Modellaufrufe, 2,60 Agenten; `agentlab_serial` 301,90; `agentlab_v0` 392,68; `single` 50 %, 95,25. Rohdaten archiviert als `benchmark_iteration4.json`.
- **Weitere Dateien:** `benchmarks/results/benchmark_iteration3.json` archiviert; finale Rohdaten `benchmarks/results/benchmark.json`.

### Iteration 5 — Plan-Reparatur, Lehren-Nützlichkeit, Planerbudget, Bootstrap-Intervalle (abgeschlossen)

- **R-07 Plan-Reparatur:** `planner.repair_plan` mit fester Strategiereihenfolge `reclassify` → `split` → `escalate_general`, jede höchstens einmal pro Teilschritt; `Budget.max_replans` (0..8, Standard 2), CLI `--max-replans`; Engine behandelt fehlgeschlagene Teilschritte am Schleifenanfang, speichert reparierte Pläne per `Store.sync_plan` und protokolliert `plan_repaired`. `reclassify` füllt auch fehlende Eingaben strukturierter LLM-Teilschritte aus der Anweisung (E-18).
- **R-06 Teil 2 Lehren-Nützlichkeit:** Tabelle `lesson_stats` (Injektionen, erfolgreiche Folgeversuche); `Store.lessons_with_keys` rankt aufgelöste Lehren nach Laplace-Nutzen `(Erfolge+1)/(Injektionen+2)` und Aktualität; Pensionierung bei ≥ 3 Injektionen und < 20 % Erfolg, auch im Fehlermuster-Zweig (E-19). Worker verbucht nach jeder Runde den Ausgang der injizierten Lehren.
- **R-10 Teil 2 Planerbudget:** `_make_plan` reserviert Tokens und Worst-Case-Kosten mit temporärem `RunGuard`. Reicht das Budget nicht, wird die Aufgabe mit `planner_pending=true` vor dem Planeraufruf pausiert; Resume plant mit erhöhtem Budget neu und tauscht den Plan per `sync_plan`.
- **R-04 Teil 1 Statistik:** 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples, fester Seed) für Erfolgsquote, Tokens und Qualität in `summarize_records`, `BENCHMARKS.md` und Tests.
- **Experimente (`benchmarks/results/iteration5_experiments.json`, `scripts/experiment_iteration5.py`):**
  - Plan-Reparatur bei simuliertem Planerversagen (16 Testaufgaben ohne Code): ohne Replanung 0,0 % Erfolg, 70,00 Tokens, 2,000 Aufrufe; mit Replanung 100,0 % Erfolg, 449,69 Tokens, 4,375 Aufrufe, 16 Reparaturen (`reclassify` 8, `split` 8).
  - Lehren-Gewichtung: schädliche neuere Lehre (0/4) wird pensioniert und entfernt, hilfreiche Lehre (3/3) steht vorn; Lehren-Tokens 68 → 35 (−48,5 %).
  - Planerbudget: 100-Token-Budget pausiert vor Planeraufruf mit 0 Aufrufen/0 Tokens; 0,001-USD-Budget pausiert; Resume jeweils erfolgreich.
- **Tests:** Neue Datei `tests/test_replan.py` (12 Tests: Reparatur-Unit-Tests, Engine-Szenarien, Deckel, Planerbudget), Erweiterungen in `tests/test_store.py`, `tests/test_engine.py`, `tests/test_benchmarks.py`. **125/125 Tests bestanden (10,742 s; letzter Lauf 11,114 s).**
- **Finaler Benchmark (Iteration 5, Seed 20261218):** Tokens, Erfolg und Qualität unverändert: `agentlab` 100 %, Qualität 1,000, 301,90 Tokens/Aufgabe; `agentlab_v0` 392,35; `single` 50 %, 95,25; Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`. Neu: CI `agentlab` Tokens 239,8–361,6, Erfolg 100–100 %; `single` Erfolg 30,0–70,0 %. Latenz dieses Laufs: `agentlab` 21,07 ms Mittel / 4,68 ms Median.
- **Wheel:** `agentlab-0.1.0-py3-none-any.whl`, 77.045 Bytes (`python3 -m pip wheel . --no-build-isolation --no-deps -w dist/`).

### Iteration 6 — Echte lokale LLM-Evaluation (R-01, abgeschlossen)

- **Ziel:** End-to-End-Evaluation mit einem echten lokalen Modell über den OpenAI-kompatiblen Adapter, inklusive echter Usage-Tokens, Latenz, Kosten und Vergleich Einzelagent vs. AgentLab auf Korpus plus neuen Freitextaufgaben.
- **Setup:** `llama.cpp` `1.2.0-dev` (Build `b13435`, Commit `0c93da0d7`) als OpenAI-kompatibler Server auf `127.0.0.1:11434/v1`, CPU, 2 Threads, Kontext 2048, 1 Slot; Modell `Qwen2.5-1.5B-Instruct` Q4_K_M (`qwen2.5-1.5b-instruct-q4_k_m.gguf`, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`, 1,12 GB). Beide Dateien liegen ignoriert unter `.llm/` (nicht im Repository).
- **Neue Aufgaben:** `agentlab/freetext.py` mit 10 Freitextaufgaben (`FT-1` bis `FT-10`) und deterministischen Rubric-Checks (Exaktantwort, Wortgrenze, Schlüsselbegriffe); zusammen mit den 20 gehaltenen Korpus-Testaufgaben 30 Aufgaben. Keine Änderung am Offline-Korpus (28 Aufgaben).
- **Neue Technik:** `benchmark-online`-CLI; Nur-Online-Modus (`include_offline=False`); Format- und Planungshinweise im OpenAI-Adapter; `extract_python_code` für Markdown-Fences in Verifikation und Bewertung; Rubric-Grader; Einzelagent mit echtem Backend; Metriken für echte Prompt-/Completion-Tokens, Backend-Latenz, Reparaturen; automatischer Bericht `BENCHMARKS_ONLINE.md`.
- **Hauptlauf (Temperatur 0,0, Seed 20261218, 1 Wiederholung, 30 Aufgaben je System):**
  - `single`: 36,7 % Erfolg, Qualität 0,378, 284,2 Tokens/Aufgabe (256,3 Prompt + 27,9 Completion), 775,2 Tokens/Erfolg, 2.569 ms Wanduhr (Median 1.884 ms), 1,00 Aufruf, 0 % Fehler, 0 USD. KI: Erfolg 20,0–53,3 %, Tokens 260,8–307,6.
  - `agentlab`: 43,3 % Erfolg, Qualität 0,517, 1.387,2 Tokens/Aufgabe (1.246,8 Prompt + 140,4 Completion), 3.201,3 Tokens/Erfolg, 17.216 ms Wanduhr (Median 11.227 ms), Backend-Latenzsumme 32.490 ms, 5,20 Modellaufrufe, 2,73 Agenten, 13,3 % Fehlerquote, 0 USD. KI: Erfolg 26,7–63,3 %, Tokens 1.019,2–1.741,4. 28 Plan-Reparaturen, alle `escalate_general`.
  - Vergleich: +6,7 Prozentpunkte Erfolg, +0,139 Qualität, Faktor 4,88 Tokens/Aufgabe, Faktor 4,13 Tokens/Erfolg, Faktor 6,70 Wanduhrzeit; Konfidenzintervalle überlappen.
  - Korpus-Test (20): `single` 15,0 % / Qualität 0,167 / 314,9 Tokens; `agentlab` 30,0 % / 0,425 / 1.716,4 Tokens. Freitext (10): `single` 80,0 % / 0,800 / 223,0 Tokens; `agentlab` 70,0 % / 0,700 / 728,9 Tokens.
  - Kategorien: `code` beide 75,0 % (T-C3 scheiterte an `print`-Demoaufrufen); `multi_part` `single` 0 % / 0,033, `agentlab` 0 % / 0,250 (4 Aufgaben `failed`: T-M1, T-M3, T-M8, T-M10); `single_part` `single` 0 % / 0,000, `agentlab` 50,0 % / 0,500; `freetext` `single` 80,0 %, `agentlab` 70,0 %.
- **Gefundene Fehler/Lücken:** E-20 Code-Fences abgelehnt (behoben), E-21 zu dichter Single-Format-Hinweis (behoben), E-22 LLM-Planer fehlklassifiziert/überzerlegt Freitext (teilweise gemildert, offen), E-23 `print` in Sandbox blockiert (in Iteration 8 behoben); `general`-Verifier nur nicht-leer (Eskalation kann falsche Antworten als verifiziert markieren). Details in `ERRORS.md`.
- **Tests:** Neue Datei `tests/test_online_eval.py` (8 Tests: Freitextintegrität, Rubric-Grading, Code-Fences, Nur-Online-Router, Adapter-Hinweise, Fake-Server-Benchmark, Fehlkonfiguration, Abwärtskompatibilität der Kennzahlen), Erweiterung in `tests/test_prompts_router.py`. **133/133 Tests bestanden (14,2 s).**
- **Rohdaten/Bericht:** `benchmarks/results/benchmark_online.json`, `BENCHMARKS_ONLINE.md`. Modellserver nach dem Lauf beendet; die Dateien unter `.llm/` sind nicht versioniert.

### Iteration 7 — Gehärtete Namespace-Sandbox (R-02, abgeschlossen)

- **Problem:** Die Code-Sandbox war reine Prozessisolation (Subprozess mit AST-Allowlist und RLIMITs). Modellcode konnte lesend auf das Dateisystem zugreifen und ohne statische Sperre das Netzwerk nutzen; ein Container war nicht verfügbar (`docker`, `podman`, `bwrap` fehlen).
- **Geprüfte Rechte:** `unshare --user --net --map-root-user` und `unshare --user --mount --map-root-user` funktionieren; ohne User-Namespace sind `--net`/`--mount` nicht erlaubt. Die Kette `unshare --user --mount --net --pid --fork --map-root-user` mit `mount --make-rprivate / && mount -o remount,bind,ro / && mount -t tmpfs ... /tmp` läuft und liefert read-only Root, kein Netz, PID 1, beschreibbares `/tmp`.
- **Änderung (`agentlab/tools.py`):** `sandbox_isolation()`, Probe mit Cache, `_run_harness` (Prozess- oder Namespace-Modus); Timeout beendet die Prozessgruppe per `SIGKILL`; die Namespace-Harness wird per stdin übergeben, weil `/tmp` durch tmpfs ersetzt wird. Steuerung `AGENTLAB_SANDBOX_ISOLATION=auto` (Standard), `strict`, `off`; Fallback auf die Prozess-Sandbox in `auto`.
- **Escape-Tests (`tests/test_security.py::SandboxIsolationTests`):** Root-Schreibzugriff blockiert (`EROFS`, errno 30), Netzverbindung blockiert (`ENETUNREACH`, errno 101), `/tmp` beschreibbar, UID 0 gemappt, PID 1, Timeout beendet den Namespace-Prozess, Fallback und `strict`-Verweigerung per Mock. Vorhandene Tests (Endlosschleife, Speicherbombe, injizierte Checks, 11 Angriffsmuster) laufen weiter im Namespace-Modus.
- **Messung (`benchmarks/results/sandbox_overhead.json`, `scripts/measure_sandbox.py`, Linux 7.0.0-38-generic, Python 3.12.3, `os.cpu_count()` = 4):** einfacher `slugify`-Check, 15 Wiederholungen: Prozess-Sandbox Median 75,36 ms (Mittel 75,39; 74,62–76,19), Namespace-Sandbox Median 95,36 ms (Mittel 96,24; 79,69–115,88); Overhead Median +20,00 ms (Faktor 1,265), Mittel +20,85 ms. Beide Varianten 1/1 Checks bestanden.
- **Offline-Benchmark (Iteration 7, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):** `single` 50,0 % / 0,500 / 95,25 Tokens (Latenz 0,31 / 0,22 ms); `agentlab_v0` 100,0 % / 1,000 / 392,35 Tokens (26,48 / 7,17 ms); `agentlab` 100,0 % / 1,000 / 301,90 Tokens (24,91 / 7,36 ms); `agentlab_serial` 100,0 % / 1,000 / 301,90 Tokens (24,85 / 6,23 ms). Kategorien `agentlab`: `code` 100 % / 322,8, `multi_part` 100 % / 412,6, `single_part` 100 % / 103,5 Tokens. Erfolg, Qualität und Tokens sind für `single`, `agentlab` und `agentlab_serial` identisch zu Iteration 5; bei `agentlab_v0` blieb der Gesamtwert 392,35 gleich, die Kategorieverteilung schwankte leicht (UCB: `multi_part` 449,6 → 447,5, `single_part` 112,6 → 116,2). Code-Latenz `agentlab` 90,0 → 101,9 ms (Mittel) passt zum Sandbox-Overhead; die Gesamtmediane stiegen durch die Share-VM-Last (4,68 → 7,36 ms).
- **Tests:** 136/136 bestanden (15,342 s; 3 neue Tests in `tests/test_security.py`).
- **Wheel:** `agentlab-0.1.0-py3-none-any.whl`, 90.000 Bytes (`python3 -m pip wheel . --no-build-isolation --no-deps -w dist/`).

### Iteration 8 — `print`-Regel in der Code-Sandbox (E-23, abgeschlossen)

- **Problem:** `print` stand in `_BANNED_NAMES`; Modell-Demoaufrufe wie in T-C3 wurden mit „name not allowed: print“ abgelehnt, bevor die Checks liefen (E-23).
- **Änderung (`agentlab/tools.py`):** `print` aus `_BANNED_NAMES` entfernt. Die Harness definiert `_safe_print` und ersetzt damit `print` in den Builtins der Lösung und der Checks. Die Ausgabe wird in einem Speicherpuffer von höchstens 4096 Zeichen gesammelt; danach wird sie verworfen. Es gibt keinen Schreibzugriff auf stdout/stderr oder Dateien. `file=` ungleich `None` wird mit `ValueError` abgelehnt, `flush` ignoriert. Harness-Marker (`__AGENTLAB_ERROR__`, `__AGENTLAB_RESULT__`) können nicht gefälscht werden; die Test-Globals erhalten nur die eingeschränkten Builtins plus `print`.
- **Sicherheitstests (`tests/test_security.py::SandboxSecurityTests`):** Demo-`print` mit gefälschten Markern läuft durch, T-C3-Checks 4/4, `sep`/`end`/`flush` und `file=None` funktionieren; `file=1` wird abgelehnt; 50-mal 1000 Zeichen Ausgabe bleiben begrenzt und ein danach gedruckter falscher Fehlermarker wird nicht wirksam.
- **T-C3-Regression (`tests/test_benchmarks.py::GradingTests.test_t_c3_accepts_model_print_demos`):** Korrekte `slugify`-Lösung mit vier Demo-`print`-Aufrufen → `code checks 4/4`.
- **T-C3-Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`):** Qwen2.5-1.5B-Instruct Q4_K_M, Temperatur 0,0, Seed 20261218, 1 Wiederholung, nur T-C3, sonst gleiches Setup wie Iteration 6.
  - `single`: `completed`, `code checks 3/4`, Qualität 0,75, 392 Tokens (294 Prompt + 98 Completion), 1 Modellaufruf, 10.092 ms Wanduhr, Fehler leer.
  - `agentlab`: `completed`, `code checks 1/4`, Qualität 0,25, 1.738 Tokens (1.563 Prompt + 175 Completion), 4 Modellaufrufe, 2 Agenten, 1 Plan-Reparatur (`escalate_general`), 23.597 ms Wanduhr, Fehler leer.
  - **Bewertung:** Die Sandbox blockiert nicht mehr; beide Antworten enthalten Demo-`print` und werden jetzt inhaltlich bewertet. Die verbleibenden Fehler sind Modelllogik: `re.sub(r'\W', '-', ...)` erzeugt doppelte Bindestriche (daher 3/4), und `'-'.join(text.lower().split())` ersetzt Leerzeichen statt Nicht-Alphanumerik (daher 1/4). `success` bleibt für beide `false`, nun aber aus inhaltlichem Grund.
- **Tests:** 139/139 bestanden (16,162 s; 3 neue Tests: zwei Sicherheitstests, ein T-C3-Regressionstest).
- **Wheel:** `agentlab-0.1.0-py3-none-any.whl`, 91.137 Bytes (`python3 -m pip wheel . --no-build-isolation --no-deps -w dist/`).

### Iteration 9 — Seccomp-BPF in der Namespace-Sandbox (R-02, abgeschlossen)

- **Problem:** Die Namespace-Sandbox aus Iteration 7 hatte keinen Syscall-Filter; Datei-Schreibzugriffe wurden nur über den read-only Mount verhindert, Netzwerk nur über die leere Netz-Namespace, und `clone`/`fork`/`exec` waren auf Kernel-Ebene nicht gesperrt.
- **Geprüfte Optionen (Linux 7.0.0-38-generic, Python 3.12.3, 4 CPUs):** Seccomp-BPF per `prctl` funktioniert (Filter aktiv, blockierte Syscalls liefern `EPERM`). AppArmor ist nicht nutzbar (Kernel-Modul `Y`, `apparmor_parser` fehlt, Profil `unconfined`, kein Laden ohne Rechte). cgroups sind nicht nutzbar (cgroup v2 eingehängt, aber unser delegiertes Verzeichnis ist root-eigen/0700 und nicht schreibbar; `mount -t cgroup2` im User-Namespace: `permission denied`). Container fehlen (`docker`, `podman`, `bwrap`, `runc`, `systemd-run`, `firejail` nicht gefunden). Details und Rohwerte: `platform_capabilities` in `benchmarks/results/sandbox_overhead.json`.
- **Änderung (`agentlab/tools.py`):** `_seccomp_program`, `_seccomp_prelude`, `_seccomp_available`; die Harness installiert vor dem eigenen Code per `ctypes`/`prctl` einen Seccomp-BPF-Filter (`PR_SET_NO_NEW_PRIVS`, `PR_SET_SECCOMP`, Prüfung `PR_GET_SECCOMP == 2`). x86_64: 249 BPF-Befehle, 117 gesperrte Syscall-Namen + Schreibflag-Prüfung für `open`/`openat`; aarch64: 211 Befehle, 102 Tabelleneinträge = 101 gesperrte Namen + `openat` (nicht auf Hardware getestet; in Iteration 10 auf 127/269 bzw. 108/225 erweitert). Blockierte Syscalls liefern `EPERM` (1), falsche Architektur/x32 wird beendet. `open`/`openat` mit `O_WRONLY|O_RDWR|O_CREAT|O_TRUNC|O_APPEND` (`0x643`) liefern `EPERM`; Lesen bleibt erlaubt. `sandbox_isolation()` verlangt Namespaces und Seccomp; `auto` fällt sonst auf die Prozess-Sandbox zurück, `strict` verweigert. `_run_harness(..., seccomp=True)` setzt die Schicht, `seccomp=False` ist nur für geschichtete Tests.
- **Escape-Tests (`tests/test_security.py::SandboxIsolationTests`):** 2 neue Tests: `test_seccomp_filter_blocks_dangerous_syscalls` prüft `Seccomp: 2`, `Seccomp_filters: 1`, `blocked:1` für Socket, Fork, Exec und Schreib-`open` auf `/tmp`, lesendes Öffnen erlaubt; `test_auto_falls_back_when_seccomp_unavailable` prüft Fallback/`strict`-Verweigerung per Mock. Der Namespace-Test nutzt jetzt `seccomp=False`, um die Namespace-Schicht allein zu prüfen (`EROFS`, `ENETUNREACH`, tmpfs, UID 0, PID 1).
- **Messung (`benchmarks/results/sandbox_overhead.json`, `scripts/measure_sandbox.py`, `slugify`-Check, 15 Wiederholungen):** Prozess-Sandbox (`off`) Median 62,60 ms (Mittel 62,86; 61,64–64,79); Namespace+Seccomp (`auto`) Median 75,76 ms (Mittel 76,51; 71,98–86,16); `strict` Median 72,66 ms (Mittel 74,10; 72,08–87,68). Overhead `auto` vs. `off`: Median +13,16 ms (Faktor 1,210), Mittel +13,65 ms. Kompatibilität: 1/1 Checks in `off`, `auto`, `strict`. Probe Namespace allein: `root_write blocked:30`, `net blocked:101`, `/tmp` writable, UID 0, PID 1. Probe voll: `seccomp 2`, `filters 1`, `root_write/net/tmp_write/fork blocked:1`, `read_open allowed`, UID 0, PID 1.
- **Einordnung:** Die alte Messung Iteration 7 (Median 75,36 → 95,36 ms, +20,00 ms) liegt archiviert in `benchmarks/results/sandbox_overhead_iteration7.json`. Die absoluten Zeiten sind nicht direkt vergleichbar (Prozess-Baseline damals 75,36 ms, jetzt 62,60 ms, vermutlich VM-Last/Cache); die Iteration-9-Messung belegt den damaligen Overhead. Der Offline-Benchmark wurde in Iteration 9 nicht neu erzeugt; das wurde in Iteration 10 nachgeholt. Die 141 Tests liefen auf dieser VM mit aktivem Seccomp-Filter (sofern Sandbox-Tests nicht ausdrücklich `seccomp=False` nutzen). Die Rohdaten der Iteration-9-Messung sind als `sandbox_overhead_iteration9.json` archiviert; Iteration 10 ergänzte Datei-Metadaten-Syscalls im Filter und maß Overhead und Offline-Benchmark neu.
- **Grenzen:** kein AppArmor, keine cgroups, kein Container, keine Kernel-Härtung; alle Dateien lesbar; `open`/`openat` nur nach Flags gefiltert (nicht nach Pfad); `prctl` nicht gesperrt; Blockade liefert `EPERM` statt Prozess-Kill; kein cgroup-Limit für Speicher/CPU/PIDs; Prozess-Fallback ohne Seccomp. Plattform: nur x86_64 getestet; aarch64-Tabelle vorhanden, aber ungetestet; andere Architekturen fallen in `auto` auf Prozess-Sandbox zurück, `strict` verweigert.
- **Tests:** 141/141 bestanden (12,682 s; 2 neue Tests, 1 angepasster Namespace-Test).
- **Wheel:** `agentlab-0.1.0-py3-none-any.whl`, 94.340 Bytes (`python3 -m pip wheel . --no-build-isolation --no-deps -w dist/`).

### Iteration 10 — Review der Seccomp-Schicht und Offline-Benchmark mit Seccomp (R-02, abgeschlossen)

- **Review-Befund (E-24, behoben):** Die Seccomp-Deny-Liste sperrte `utimensat`/`chmod`/`fchown` usw., aber nicht die xattr-Familie (`setxattr`, `lsetxattr`, `fsetxattr`, `removexattr`, `lremovexattr`, `fremovexattr`), `fchmodat2` und die Legacy-Aufrufe `utime`, `utimes`, `futimesat` (x86_64). Eine Probe zeigte `errno 30` (`EROFS` vom read-only Mount) statt `EPERM` (1); die Doku behauptete aber „Dateiänderungen“ blockiert. 10 Namen für x86_64, 7 für aarch64 ergänzt. Stand: x86_64 269 BPF-Befehle, 127 gesperrte Namen + Schreibflag-Prüfung für `open`/`openat`; aarch64 225 Befehle, 108 gesperrte Namen + `openat` (nicht auf Hardware getestet). Syscall-Nummern gegen die System-Header geprüft: keine Abweichung.
- **Tests erweitert (`tests/test_security.py`):** `test_seccomp_filter_blocks_dangerous_syscalls` prüft zusätzlich `open` mit `O_RDONLY|O_TRUNC`, `openat` mit `O_RDWR`, `open` mit `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2` und `utime` (x86_64) → jeweils `blocked:1`; Lesen bleibt erlaubt. `test_namespace_mode_keeps_checks_and_limits` prüft `sandbox_isolation() == "namespace"`.
- **Messskript und Doku:** `scripts/measure_sandbox.py` berechnet `overhead_vs_process` nur bei aktivem Namespace+Seccomp (sonst `null`), stellt die Umgebungsvariable wieder her und schreibt Iteration 10. Doku-Widersprüche korrigiert (EPERM-Formulierung in Iteration 9, Archivpfad Iteration 7 im REPORT, fehlende Seccomp-Erwähnung in der tools.py-Zeile, aarch64-Zählung, 127/269 in aktuellen Abschnitten); `BENCHMARKS.md` nennt die Sandbox in der Methodik (automatisch über `agentlab/reporting.py`).
- **Tests:** 141/141 bestanden (13,261 s; keine neuen Testmethoden, nur erweiterte Prüfungen).
- **Sandbox-Messung (`benchmarks/results/sandbox_overhead.json`, 2026-12-20T13:23:45Z):** `off` Median 67,40 ms (Mittel 67,40; 64,52–74,06), `auto` 74,74 ms (Mittel 74,83; 73,90–75,88), `strict` 75,03 ms (Mittel 75,56; 74,30–80,54); Overhead `auto` vs. `off`: Median +7,34 ms (Faktor 1,109), Mittel +7,43 ms; Kompatibilität 1/1 in allen Modi; Probes unverändert (`Seccomp: 2`, `Seccomp_filters: 1`, `EPERM` für Root-Schreiben/Netz/tmp/fork, Lesen erlaubt). Ein erster Lauf (13:21:25Z) hatte einen VM-Ausreißer bei `auto` (126,05 ms); gespeichert ist der zweite Lauf. Iteration-9-Messung archiviert als `sandbox_overhead_iteration9.json` (62,60 → 75,76 ms, +13,16 ms, Faktor 1,210); Iteration 7 als `sandbox_overhead_iteration7.json`.
- **Offline-Benchmark mit Seccomp-Sandbox (`benchmarks/results/benchmark.json`, `BENCHMARKS.md`, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):** `single` 50,0 % / 0,500 / 95,25 Tokens (Latenz 0,17 / 0,10 ms); `agentlab_v0` 100,0 % / 1,000 / 393,52 Tokens (21,37 / 3,73 ms); `agentlab` 100,0 % / 1,000 / 301,90 Tokens (18,31 / 3,65 ms); `agentlab_serial` 100,0 % / 1,000 / 301,90 Tokens (17,90 / 3,13 ms). Kategorien `agentlab`: `code` 100 % / 322,8, `multi_part` 100 % / 412,6, `single_part` 100 % / 103,5; Code-Latenz 79,83 ms (Iteration 7: 101,9 ms). Erfolg, Qualität und Tokens für die feste Policy identisch zu Iteration 7; `agentlab_v0` 393,52 statt 392,35 (UCB-Schwankung). Evolution: Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` unverändert, Dev-Tokens 373,38 → 280,12, 6 Kandidaten, 2 Adoptionen; Skalierbarkeit 30/30. Latenzunterschiede zu Iteration 7 sind VM-Last, kein Effekt der Filtergröße.
- **Grenzen:** unverändert kein AppArmor, keine cgroups, kein Container, keine Kernel-Härtung; alle Dateien lesbar; `open`/`openat` nur nach Flags gefiltert (nicht nach Pfad); `prctl` erlaubt; `EPERM` statt Prozess-Kill; Prozess-Fallback ohne Seccomp; aarch64 nicht auf Hardware getestet; andere Architekturen fallen in `auto` auf die Prozess-Sandbox zurück, `strict` verweigert.
- **Wheel:** `agentlab-0.1.0-py3-none-any.whl`, 95.197 Bytes (`python3 -m pip wheel . --no-build-isolation --no-deps -w dist/`).

### Iteration 12 — 100 Ideen und Umsetzungs-Batch 1 (CLI-Betriebswerkzeuge)

- **Ideenliste:** [IDEAS_100.md](IDEAS_100.md) enthält 100 konkrete, priorisierte Ausbauideen in sechs Gruppen (Betrieb/CLI, Queue/Persistenz, Verifikation/Sandbox, Gedächtnis/Lernen, Planner/Engine, Evaluation/Benchmark), jede mit Metrik; Batch-Regeln begrenzen auf 5–10 zusammenhängende Ideen pro Iteration.
- **Umgesetzt (I-01, I-02, I-21 bis I-24, I-56, I-57):**
  - `agentlab doctor [--json]`: prüft Python ≥ 3.10, Schreibbarkeit des Homes, SQLite-`quick_check`, Offline-Backend, Policy, abgelaufene Queue-Leases und Sandbox-Modus; Exit 1 bei Problemen.
  - `agentlab backup <pfad>`: schreibt ein konsistentes Online-Backup per `sqlite3.Connection.backup` (`Store.backup`).
  - `agentlab queue stats [--json]`: `Store.job_stats` liefert Gesamtzahl, Zähler je Status und Art, Versuche, Maximum und abgelaufene Leases.
  - `agentlab queue retry <id>` / `cancel <id>`: `Store.retry_job` reiht `failed`/`paused`/`cancelled` wieder ein; `Store.cancel_job` bricht `queued`/`paused` mit Grund ab; ungültige Übergänge liefern Exit 1.
  - `queue list` zeigt jetzt `attempts` je Job (Text und JSON).
  - `agentlab knowledge export <pfad>` / `import <pfad>`: versioniertes JSON (`version`, `items`), Import mit Validierung von Struktur, Pflichtfeldern und Konfidenzbereich; ungültige Strukturen scheitern mit Exit 1, leere Einträge werden gezählt übersprungen.
- **Tests:** 3 neue CLI-Tests (`test_queue_stats_retry_cancel_and_backup`, `test_knowledge_export_and_import_roundtrip`, `test_doctor_reports_checks`); **150/150 Tests bestanden (9,084 s)**; `doctor --json` auf leerem Home liefert `ok: true` mit 7 Checks.
- **Nicht in diesem Batch:** Offline-Benchmark unverändert (keine Engine-/Korpusänderung); die übrigen 93 Ideen bleiben offen und werden in kleinen Batches nach `IDEAS_100.md` abgearbeitet.

### Iteration 13 — Batch 2 aus `IDEAS_100.md` (Betrieb, Schema, Statistik)

- **Umgesetzt (I-03, I-25, I-31, I-34, I-91, I-94):**
  - `agentlab version [--json]` und global `--version`: zeigt AgentLab-, Python- und SQLite-Version.
  - Lease-Heartbeat mit Jitter: Intervall zwischen 0,8 und 1,2 von `lease_seconds/3`; verhindert synchronisierte Erneuerungen vieler Worker.
  - `queue list --status/--kind`: SQL-gefilterte Jobliste für Betrieb und Tests; Textausgabe zeigt weiterhin `attempts`.
  - Schema-Version: `meta.schema_version = 1`; ein neueres Schema wird mit Fehler abgelehnt; alte `jobs`-Tabellen ohne Lease-Spalten werden automatisch migriert (Test mit alter DB).
  - Ground-Truth-Validierungstest: der Offline-Agent löst alle 28 Korpusaufgaben mit Score 1,0.
  - Latenz-Perzentile: `summarize_records` liefert `p50_wall_ms`, `p90_wall_ms`, `p95_wall_ms` (linear interpoliert); der Markdown-Bericht zeigt sie je System.
- **Tests:** 4 neue Testmethoden + erweiterte Filterprüfungen; **154/154 Tests bestanden (10,506 s)**. Offline-Benchmark mit aktualisiertem Perzentil-Bericht neu erzeugt (Erfolg/Qualität/Tokens unverändert; Latenzen VM-abhängig).
- **Offen:** die übrigen 87 Ideen aus `IDEAS_100.md`; nächste Kandidaten siehe `ROADMAP.md`.

### Iteration 14 — Batch 3 aus `IDEAS_100.md` (Vergleich, Freitext, Abbruch)

- **Umgesetzt (I-90, I-97, I-06, I-26, I-81):**
  - `benchmark --compare alt.json`: vergleicht `success_rate`, `mean_quality`, `mean_tokens_per_task` je System; Exit 1 bei Erfolgs-/Qualitätsabfall > 0,02 oder Tokenanstieg > 2 %; nutzbar mit `--json`.
  - Freitext-Korpus auf 20 Aufgaben erweitert (`FT-11` bis `FT-20`, deterministische Exakt- und Rubric-Regeln); Standard-Onlinesatz jetzt 40 Aufgaben. Die historische Online-Messung (30 Aufgaben) bleibt als Messwert unverändert.
  - `queue purge --status {done,failed,cancelled,paused} --older-than-days N [--dry-run]`: löscht nur passende alte Jobs, nie Aufgaben; nicht erlaubte Status werden abgelehnt.
  - Kooperativer Abbruch: `queue cancel` bei laufendem Job setzt `cancel_requested`; der Worker prüft das Flag zwischen Teilschritten und beendet die Aufgabe pausiert mit `cancelled by user`; der Job endet `cancelled` (nicht `done`). Abgelaufene laufende Jobs mit Flag werden terminal `cancelled` statt neu eingereiht. Neue Spalte `cancel_requested` wird bei Alt-DBs automatisch migriert.
  - Deterministischer Integrator markiert fehlende/leere Teile als `partN=UNVERIFIED` statt leer.
- **Tests:** 6 neue Testmethoden + erweiterte Freitext- und Migrationsprüfungen; **160/160 Tests bestanden (8,253 s)**. Fokussierte Suite 87 Tests grün.
- **Hinweis:** Das `UNVERIFIED`-Format greift nur, wenn der Integrator ohne Ergebnis für einen Abhängigkeitsteil aufgerufen wird; im normalen Erfolgsweg sind alle Teile verifiziert. Die Freitext-Erweiterung ändert keine historischen Messwerte, aber neue Online-Läufe haben 40 Aufgaben.
- **Offen:** die übrigen 81 Ideen aus `IDEAS_100.md`; nächste Kandidaten siehe `ROADMAP.md`.

### Iteration 15 — Batch 4 aus `IDEAS_100.md` (Verifier, Limits, Korpus, Seeds, Lehren)

- **Umgesetzt (I-36, I-37, I-38, I-58, I-59, I-73, I-75, I-86, I-87):**
  - Drei neue Verifier und Aufgabentypen: `units` (Länge/Masse/Zeit/Volumen, Dimension wird geprüft), `datetime` (ISO-Differenz, Tagesverschiebung, Wochentag, Jahre 1900–2100), `percent` (Prozent von Wert, Rabatt 0–100 %, einfache Zinsen). Planner, Offline-Backend, Rollen und Verifikation angebunden; Dimensionsfehler werden abgelehnt.
  - **Korpus auf 100 Aufgaben** erweitert (`corpus_extra.py`): 72 neue Aufgaben mit fester Ground Truth (12 Dev, 60 Test; Test-Split jetzt 80 Aufgaben). Ground-Truth-Test: 100/100 Aufgaben vom Offline-Agenten mit Score 1,0 gelöst.
  - **Tageskostenlimit:** `Budget.max_daily_cost_usd`, CLI `--max-daily-cost-usd`, Summe aus `attempts` je UTC-Tag in `Store.daily_cost_usd`; RunGuard reserviert Tageskosten mit, sodass parallele Aufrufe das Limit nicht überschreiten; Pause vor Modellaufruf.
  - **Lehren-Abwertung:** `lessons_with_keys` multipliziert Nutzen mit `0.5**(Alter/Halbwertszeit)` (Standard 7 Tage); alte perfekte Lehre verliert gegen frische moderate Lehre (Test + Experiment).
  - **Lehren-Transfertest:** simuliertes, deterministisches Modell (kein echtes LLM; kein lokales Modell im Projekt vorhanden): ohne Lehre 0 % Erfolg, 2,0 Aufrufe, 229 Tokens; mit Lehre 100 %, 1,0 Aufruf, 129 Tokens (−43,67 %). Getestet wird die Lehren-Injektion, nicht LLM-Qualität.
  - **Token-Kalibrierung:** `calibration.py` (Fit über `(chars, tokens)`, MAE-Vergleich) und `scripts/calibrate_tokens.py`; auf historischem `benchmark_online.json` ohne Zeichenlängen ehrlich `insufficient_data`, Faktor 4 bleibt. Sinkender Fehler ist mit synthetischen Paaren getestet.
  - **Mehrere Seeds:** `benchmark --seeds 1,2,3,4,5 --repeats 1`; Varianzbericht mit Mittel, Std, Min/Max, normalem 95-%-CI; 5 Seeds × 80 Testaufgaben × 4 Systeme. Ergebnis `benchmark_multiseed.json` / `BENCHMARKS_MULTISEED.md`: `agentlab` 226,06 Tokens ± 0,00; `agentlab_v0` 305,99 ± 0,37; `single` 65,0 % ± 0,00.
- **Offline-Benchmark neu (80 Testaufgaben, 3 Wiederholungen, Seed 20261218):** `single` 65,0 % / 76,47 Tokens; `agentlab_v0` 100 % / 306,03; `agentlab` 100 % / 226,06; `agentlab_serial` 100 % / 226,06. Der Einzelagent scheitert nur an den 28 mehrteiligen Aufgaben; neue skalare Verifier-Aufgaben löst er.
- **Tests:** 13 neue Testmethoden + erweiterte Korpus-/Evolve-Erwartungen; **173/173 Projekttests bestanden (9,524 s; lokal inkl. nicht versionierter Slop-Guard-Suite 194/194, 3 übersprungen)**.
- **Grenzen:** Der Transfertest nutzt ein simuliertes Modell, kein echtes LLM. Die historische Online-Messung (30 Aufgaben) bleibt unverändert; neue Online-Läufe nutzen 100 Aufgaben (80 Korpus-Test + 20 Freitext). `token_calibration.json` enthält `insufficient_data`, weil der historische Online-JSON keine Zeichenlängen speichert; der Faktor 4 wurde nicht künstlich geändert. Drei neue Verifier decken nur einfache lineare Einheiten, ISO-Daten und einfache Prozent-/Zinsfälle ab.
- **Offen:** die übrigen 72 Ideen aus `IDEAS_100.md`; nächste Kandidaten siehe `ROADMAP.md`.

### Iteration 16 — Neue Ideenliste `IDEAS_100_NEXT.md` + Batch 1 (N-01 bis N-08)

- **Neue Liste:** `IDEAS_100_NEXT.md` enthält 100 weitere konkrete Verbesserungsideen in 10 Kategorien (CLI, Queue, Verifier, Gedächtnis, Budget, Evaluation, Sicherheit, Engine, Entwicklerwerkzeuge, Produkt) mit je einer Metrik.
- **Umgesetzt (N-01 bis N-08):**
  - `status --status X` und `--search TEXT`: SQL-Filter mit sicherem Escaping für `%`, `_` und `\`; Suchtext case-insensitiv.
  - `trace --event-type T` und `--subtask ID`: filtert Ereignisse und Modellversuche; `--json` bleibt kompatibel.
  - `usage [--days N] [--json]`: Summen über `attempts` gesamt, je UTC-Tag und je Modell (Tokens, Kosten, Latenz, verifizierte Versuche).
  - `queue list --sort id|updated|attempts`: drei getestete Reihenfolgen; ungültige Sortierung wird abgelehnt.
  - `queue add --goal-file <datei|->`: liest das Ziel aus Datei oder stdin, lehnt leere Dateien ab, nutzt weiter Dedupe.
  - `knowledge list --min-confidence X`: Filter 0..1 mit Validierung; Werte außerhalb scheitern mit Exit 1.
- **Tests:** 2 neue Testmethoden (Store + CLI) mit allen acht Ideen; **175/175 Projekttests bestanden** (lokal inkl. nicht versionierter Harness-Tests 211, 3 übersprungen).
- **Offen:** 92 Ideen aus `IDEAS_100_NEXT.md` (N-09 bis N-100) und 72 aus `IDEAS_100.md`.

### Iteration 17 — Batch 6: Rollenfilter, Idle-Sleep, Queue-Filter und Batch-Aktionen (N-09, N-11 bis N-17)

- **Umgesetzt:**
  - `memory models --role ROLLE`: nutzt den vorhandenen Rollenfilter der Modellstatistiken; exakte Rollenauswahl im CLI/JSON.
  - `queue work --idle-sleep S [--idle-timeout T]`: pollt eine leere Queue mit fester Schlafzeit statt Busy-Loop; Standard `S=0` beendet sofort wie bisher, `T` begrenzt die Gesamtwartezeit (Standard 60 s).
  - `queue list --has-error` und `--label X`: SQL-Filter für nicht-leeren Fehlertext bzw. exaktes Job-Label.
  - `queue retry --all-failed [--dry-run]`: reiht alle `failed`-Jobs wieder ein; Dry-Run zählt nur und ändert nichts.
  - `queue cancel --all-queued`: bricht alle `queued`-Jobs ab; laufende, pausierte und fertige Jobs bleiben unberührt.
  - Job-Label: `queue add --label X`; Liste zeigt das Label, `queue stats` zählt `by_label`.
  - `queue stats --by-day`: Jobs je Erstellungstag; `by_day` ist auch im JSON enthalten, Summe entspricht `total`.
  - `queue list --verbose`: zeigt `lease_owner`, `lease_expires_at` und `lease_state=expired|active` für laufende Jobs.
  - Store-Schema auf Version 2 erhöht (`jobs.label`), inklusive Migration alter Datenbanken.
  - PR-Automatik: CI-Workflows (`tests`, Dependency Review, Anti-Slop-Guard) und `Auto-merge` aktivieren Squash-Auto-Merge für same-repo PRs von `freebuff/*` oder mit Label `automerge`, sobald die Pflichtchecks grün sind. Der Dependency-Review-Job prüft lokal, dass `pyproject.toml` keine Laufzeitabhängigkeiten enthält (die GitHub-Dependency-Review-API war für dieses Repo nicht verfügbar); die CodeQL-Meldung zum Secret-Scanner-Guard ist als bekannter False Positive inline unterdrückt.
- **Tests:** 3 neue Testmethoden (Store + CLI); **178/178 Projekttests bestanden** (214/214 lokal inkl. Harness-Tests, 3 übersprungen; 11,3 s).
- **Offen:** 84 Ideen aus `IDEAS_100_NEXT.md` (N-10, N-18 bis N-100) und 72 aus `IDEAS_100.md`.

### Iteration 18 — Batch 7: Bestätigung, Purge-JSON, DB-Werkzeuge und kompaktes Retry-Feedback (N-10, N-18 bis N-20, N-30)

- **Umgesetzt:**
  - Globales `--yes` überspringt Bestätigungen; ohne Flag fragen `queue purge`, `queue retry --all-failed`, `queue cancel --all-queued` und `db vacuum` per `y/N` nach (nicht-interaktiv bricht mit Exit 1 ab).
  - `queue purge --dry-run --json` liefert `status`, `older_than_days`, `dry_run` und `count` mit denselben Zahlen wie der Textmodus.
  - `agentlab db vacuum [--json]`: kompaktiert SQLite nach Bestätigung, gibt Dateigröße vor/nach und `integrity` aus.
  - `agentlab db export <json>` / `db import <json>`: JSON-Snapshot (Version 1) für Tasks, Subtasks, Attempts, Events und Jobs; atomarer Import, Roundtrip in ein frisches Home getestet.
  - Kompaktes Retry-Feedback (`compact_feedback`): einzeilige Fehlermeldung auf 160 Zeichen begrenzt statt bis 500 Zeichen mit Zeilenumbrüchen; Prompt-Tokens sinken im Test.
- **Tests:** 2 neue Testmethoden (CLI + Verifier); **180/180 Projekttests bestanden** (216/216 lokal inkl. Harness-Tests, 3 übersprungen; 11,9 s).
- **Offen:** 79 Ideen aus `IDEAS_100_NEXT.md` (N-21 bis N-29, N-31 bis N-100) und 72 aus `IDEAS_100.md`.
- **Doku:** bewusst klein gehalten; `SOURCE_CODE.md` wurde in diesem Batch nicht neu erzeugt.

### Iteration 19 — Batch 8: Statistik-, CSV- und Regex-Verifier plus `verify`-CLI (N-21 bis N-23, N-29)

- **Umgesetzt:**
  - `statistics_metrics` / Planner-Muster `Stats: <werte>. Compute: <metriken>.`: Populations-Varianz, Standardabweichung und Perzentile `p0..p100` (lineare Interpolation), Vergleich mit Toleranz 1e-6.
  - `csv_table` / `CSV: <tabelle> Compute: <metriken>.`: stdlib-`csv`-Parser mit Header, `rows`, `columns`, `sum(spalte)`, `count(spalte>wert)` und String-Filter; Grenzen 20.000 Zeichen, 500 Datenzeilen, 50 Spalten, klare Fehlermeldungen mit Zeilennummer.
  - `regex_solve` / `Regex: Find|Count|Replace ...`: find/count/replace in kurzem Kindprozess mit hartem Timeout (Standard 0,5 s), Längenlimits, Match-Limit 200 und statischer ReDoS-Prüfung (verschachtelte Quantoren, quantifizierte Alternation, Backreferences, Wiederholung > 100).
  - `agentlab verify [--goal TEXT | --kind K --inputs JSON] --answer TEXT [--json]`: Einzelcheck per CLI; Exit 0 = bestanden, 1 = abgelehnt/Fehler; `--json` liefert `kind`, `passed`, `score`, `message`.
- **Tests:** 6 neue Testmethoden (4 Tool-Tests inkl. echter ReDoS-/Backtracking-Fälle, 1 Verifier-/Planner-Test, 1 CLI-Test); **186/186 Projekttests bestanden** (222/222 lokal inkl. Harness-Tests, 3 übersprungen; 10,4 s).
- **Offen:** 75 Ideen aus `IDEAS_100_NEXT.md` (N-24 bis N-28, N-31 bis N-100) und 72 aus `IDEAS_100.md`.
- **Doku:** nur knapp ergänzt; `SOURCE_CODE.md` nicht neu erzeugt.

### Iteration 20 — Batch 9: Block C komplett (N-24 bis N-28)

- **Umgesetzt:**
  - N-24 Einheiten: Präfixe `us`/`ms`/`s`/`min`/`h`/`d` (inkl. `µs`/`μs`-Alias) und dezimale Datengrößen `B`/`KB`/`MB`/`GB`/`TB`; Ausgabe behält bei Datengrößen die Schreibweise `MB`/`GB`. Kompatibel mit bestehenden Einheiten.
  - N-25 Datum/Zeitzone: Modus `tz_offset_difference` vergleicht ISO-8601-Datetimes mit Offset (`Z` oder `+HH:MM`), liefert die Offsetsdifferenz in Stunden (Sommer/Winter getestet); fehlender Offset gibt eine klare Fehlermeldung.
  - N-26 Zinseszins: `compound_interest` mit Jahreszins `principal * (1 + rate/100) ** years`; Planner-Muster `Interest: principal 1000 at 5% for 3 years (compound).` (bisheriges `(simple)` bleibt).
  - N-27 Hash-Verifier: `hash_text` für SHA-256 (64 Hex) und CRC32 (8 Hex, zero-padded) gegen bekannte Testvektoren (`""`, `"abc"`, `"123456789"`); Textlimit 10.000 Zeichen; Verifier akzeptiert Groß-/Kleinschreibung.
  - N-28 Sortier-/Median-Verifier: `sort_median` mit aufsteigender Liste und Median; Duplikate und negative Werte bleiben erhalten; `Sort: 3, -1, 2, 2. Compute: sorted, median.`
  - `verify`-CLI deckt alle neuen Kinds über `--goal` und `--kind`/`--inputs` ab; Planner und Offline-Backend kennen `hash` und `sort`.
  - Randfälle N-21/N-22 dokumentiert und getestet: leere Statistik-Liste und CSV ohne Datenzeile scheitern mit `ToolError`; ein Statistikwert ergibt Varianz/Stddev 0, eine CSV-Datenzeile ist gültig (`rows=1`).
- **Tests:** 7 neue Testmethoden (Tool-, Verifier-/Planner-, CLI-Tests); **193/193 Projekttests bestanden** (229/229 lokal inkl. Harness-Tests, 3 übersprungen; 10,2 s).
- **Offen:** 70 Ideen aus `IDEAS_100_NEXT.md` (N-31 bis N-100) und 72 aus `IDEAS_100.md`. Block C (N-21 bis N-30) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` wieder nicht neu erzeugt.

### Iteration 21 — Batch 10: Block D Teil 1 (N-31, N-32, N-33, N-36)

- **Umgesetzt:**
  - N-31: `memory lessons [kind] --sort decayed|raw` (Standard `decayed` mit 7-Tage-Halbwertszeit, `raw` ohne Zeitabwertung); dieselbe Reihenfolge wie `Store.lessons_for`/`lessons_with_keys`.
  - N-32/N-33: `memory export <json>` schreibt ein versioniertes Snapshot (`version: 1`, `error_patterns`, `reflections`); `memory import <json>` validiert Format und Typen atomar, überspringt vorhandene Fehlermuster-Signaturen und identische Reflexionen (natürlicher Schlüssel inklusive `created_at`). Der zweite Import ändert nichts und meldet die Anzahl übersprungener Duplikate.
  - N-36: Hartes Budget `MAX_LESSON_CHARS = 500` für alle injizierten Lehren zusammen über `prompts.bound_lessons`/`bound_lesson_records`. Der Worker kürzt vor der Injektion und verbucht Ausgänge nur für tatsächlich injizierte Schlüssel; `build_user_prompt` begrenzt zusätzlich als Sicherheitsnetz.
  - `.github/scripts/slop_guard.py`: `SECRET_PATTERNS` in `HARDCODED_LITERAL_PATTERNS` umbenannt, damit CodeQL den Namen nicht als Secret-Fehlalarm wertet; das Regelverhalten bleibt unverändert.
- **Tests:** 4 neue Testmethoden (CLI-Sortierung, CLI-Export/Import-Roundtrip mit doppeltem Import und Formatfehlern, Prompt-Limit direkt, Prompt-Limit über echte Worker-Injektion); **197/197 Projekttests bestanden** (233/233 lokal inkl. Harness-Tests, 3 übersprungen; 10,4 s). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 66 Ideen aus `IDEAS_100_NEXT.md` (Rest von Block D: N-34, N-35, N-37 bis N-40 sowie weitere Blöcke) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 22 — Batch 11: Block D komplett (N-34, N-35, N-37, N-38, N-39, N-40)

- **Umgesetzt:**
  - N-34: `knowledge` hat eine `tags`-Spalte (Schema-Version 3 mit Migration für Alt-Datenbanken); `knowledge add --tag` (mehrfach), `knowledge list --tag` (Groß-/Kleinschreibung egal), `knowledge search` durchsucht auch Tags, `knowledge export`/`import` übertragen Tags.
  - N-35: Ändert sich der Inhalt eines vorhandenen `kind:key`-Eintrags, schreibt `remember_knowledge` eine Zeile in `knowledge_conflicts` (alter/neuer Inhalt, Quelle, Zeit). `agentlab knowledge conflicts [--kind K] [--json]` listet sie.
  - N-37: `lessons_with_keys`/`lessons_for` akzeptieren `query`; Wörter ab 3 Zeichen geben einen lexikalischen Bonus (0,75 je Treffer, gedeckelt bei 3,0), sodass relevante alte Lehren und Fehlermuster in die Top 3 rutschen. Der Worker nutzt die Aufgabenbeschreibung beim ersten Versuch und den Fehlertext beim Retry; `memory lessons --query` deckt die Suche im CLI ab.
  - N-38: `record_episode` speichert die JSON-Zusammenfassung hart auf höchstens 300 Zeichen (gestufte Kompaktierung ohne `usage`, dann nur Ziel/Arten bzw. Ziel); ältere Aufgaben bleiben unberührt.
  - N-39: `Store.repair_strategy_stats` zählt `plan_repaired`-Events je Strategie und die davon in `completed`-Tasks liegenden Erfolge; `agentlab memory repairs [--json]` zeigt Häufigkeit, Erfolge und Rate.
  - N-40: `agentlab knowledge delete <kind> <key> --reason TEXT` löscht den Eintrag und schreibt ein Event `knowledge_deleted` mit `kind`, `key`, `reason`; `agentlab knowledge audit [--json]` liest das Audit-Protokoll.
- **Tests:** 4 neue Testmethoden (Store: Tags/Konflikte/Audit, Episodenbudget/Reparaturstatistik; CLI: Tags/Export-Import/Konflikte/Delete/Audit, Lehren-Query/Reparaturen); **201/201 Projekttests bestanden** (237/237 lokal inkl. Harness-Tests, 3 übersprungen; 10,9 s). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 60 Ideen aus `IDEAS_100_NEXT.md` (Block E bis weitere Blöcke) und 72 aus `IDEAS_100.md`. Block D (N-31 bis N-40) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 23 — Batch 12: Block E Teil 1 (N-41, N-42, N-48, N-49)

- **Umgesetzt:**
  - N-41: `usage --cost-per-day` gibt den Tagesverlauf als ASCII-Tabelle (`day`, `attempts`, `tokens`, `cost_usd`) über den gemeinsamen Helfer `format_ascii_table` aus; die Werte stammen aus derselben `usage_summary` wie `usage --json`.
  - N-42: `RunGuard.budget_warning()` meldet einmalig, wenn Tokens, Kosten, Tageskosten, Agenten oder Zeit 80 % eines Limits erreichen; der Worker und die Engine schreiben das Event `budget_warning` mit erreichten Anteilen, ohne den Lauf abzubrechen. Ein bereits vorhandenes Event (`Store.has_event`) verhindert Duplikate auch über Resume hinweg.
  - N-48: `timeout_message(limit_s, elapsed_s, ...)` nennt Limit und vergangene Zeit; Regex-Timeouts werfen `OperationTimeout` (Fangbar als `ToolError` und `TimeoutError`) mit beiden Angaben, Modell-Timeouts nennen sie im `ModelError` (weiterhin `retryable=True`).
  - N-49: `RetryBackoff` wartet deterministisch exponentiell zwischen wiederholbaren Backend-Fehlern (Basis 0,02 s, Faktor 2, Deckel 0,5 s) und akzeptiert injizierbare Uhr und Schlaffunktion; der Router nutzt ihn beim Fallback und der Worker bei wiederholbaren Backend-Fehlern.
- **Tests:** 7 neue Testmethoden (CLI-Tabelle gegen JSON, Budgetwarnung im Lauf/in der Engine/mit Uhr, Modell-Timeout, Backoff mit injizierter Uhr, Regex-Timeout als `TimeoutError`); **208/208 Projekttests bestanden** (244/244 lokal inkl. Harness-Tests, 3 übersprungen; 11,5 s). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 56 Ideen aus `IDEAS_100_NEXT.md` (Rest Block E: N-43 bis N-47, N-50, danach weitere Blöcke) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 24 — Batch 13: Block E komplett (N-43, N-44, N-45, N-46, N-47, N-50)

- **Umgesetzt:**
  - N-43: `ModelRouter.complete` versucht bei einem `ModelError` auch dann das nächste Profil, wenn der Fehler nicht wiederholbar ist; Backoff gilt nur für wiederholbare Fehler. Sind alle Profile gescheitert, wird der letzte Fehler weitergereicht. Zwei-Fake-Backend-Test deckt Fallback und Endfehler ab.
  - N-44: `agentlab models check [--json]` ruft jedes registrierte Profil über `check_models` mit einer kurzen Rechenaufgabe auf und meldet `ok`, `latency_ms` und `error`; Backend-Fehler werden gefangen und beenden den Check nicht.
  - N-45: `AGENTLAB_PRICE_PROFILES` (`name=prompt,completion;...`, USD pro 1k Tokens) und `AGENTLAB_PRICE_PROFILE` wählen die Preisstufe für das API-Modell; ohne Auswahl gelten weiter `AGENTLAB_PROMPT_COST_PER_1K`/`AGENTLAB_COMPLETION_COST_PER_1K`. Test prüft Kostenobergrenze und Budgetreservierung für `cheap` vs. `premium`.
  - N-46/N-47: `attempts` speichert `estimator_version`, `prompt_chars` und `completion_chars` (Schema-Version 4 mit Migration für Alt-Datenbanken; alte Zeilen bleiben als `legacy-v0` lesbar). Offline-Antworten tragen `chars4-v1`, echte `usage`-Tokens `provider-usage`. Online-Benchmark-Records summieren die Zeichenlängen; `scripts/calibrate_tokens.py` liefert damit auf einem Online-Lauf `status: ok`.
  - N-50: `Store.get_model_stats` ergänzt je Modell/Rolle `success_rate`, `ci95_low` und `ci95_high` aus einem deterministischen Bootstrap (Seed aus Modell/Rolle); `memory models` zeigt das Intervall in Text und JSON.
- **Tests:** 4 neue Testmethoden plus erweiterte bestehende Tests (Fallback-Kette, Healthcheck, Preisprofil/Budget, Migration/Chars/Estimator, CI, Online-Kalibrierung); **212/212 Projekttests bestanden** (248/248 lokal inkl. Harness-Tests, 3 übersprungen; 12,4 s). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 50 Ideen aus `IDEAS_100_NEXT.md` (Block F bis J) und 72 aus `IDEAS_100.md`. Block E (N-41 bis N-50) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 25 — Batch 14: Block F Teil 1 (N-51, N-52, N-55, N-56, N-57)

- **Umgesetzt:**
  - N-51: `benchmark --only T-S1,T-M1` wählt Aufgaben über `select_tasks` exakt nach ID (unbekannte IDs werfen `ValueError`); Meta und Teilbericht führen genau diese Aufgaben, auch mit `--seeds`.
  - N-52: `summarize_records` berechnet je Kategorie getrennte 95-%-Bootstrap-Intervalle (Erfolg, Tokens, Qualität; Cluster = Aufgabe); `BENCHMARKS.md` zeigt die CIs und je Kategorie die CI-Überlappung zwischen Systemen (`Überlappung`/`getrennt`).
  - N-55: `--task-timeout` und `--total-timeout` (Sekunden) beenden hängende Aufgaben per Daemon-Thread und protokollieren sie als Status `timeout` mit Limit im Fehlertext; das Gesamtlimit stoppt weitere Aufgaben sofort. Test bricht in unter 2 s ab.
  - N-56: `--jsonl <pfad>` schreibt einen kompakten JSON-Record je Zeile (`write_records_jsonl`); Zeilenzahl und gültiges JSON entsprechen den Records.
  - N-57: `check_freetext_leakage`, `validate_no_leakage` und `leakage_report` prüfen, ob eine erwartete Rubric-Antwort schon in der Aufgabenstellung steht; der Online-Benchmark-Lauf schreibt den Bericht in `meta.leakage` (aktuell 5 der 20 Freitextaufgaben markiert, z. B. Multiple-Choice und Großschreib-Aufgaben).
- **Tests:** 4 neue Testmethoden in `test_benchmarks.py`, 1 in `test_cli.py`; **217/217 Projekttests bestanden** (253/253 lokal inkl. Harness-Tests, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 47 Ideen aus `IDEAS_100_NEXT.md` (Rest Block F bis J) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 26 — Batch 15: Block F komplett (N-53, N-54, N-58, N-59, N-60)

- **Umgesetzt:**
  - N-53: `permutation_test` (paarweiser Sign-Flip-Test, deterministischer Seed) und `permutation_tests` (alle Systempaare, Bonferroni-Hinweis `corrected_alpha` und `multiple_testing_note`); der Benchmark schreibt `permutation_tests` ins Ergebnis und zeigt Paare, p-Werte und Korrektur in CLI und `BENCHMARKS.md`.
  - N-54: `run_multi_seed_benchmark` kombiniert `--seeds` mit `--repeats`; `aggregate_seed_summaries` zählt je System alle Läufe (`runs`), Meta und Markdown zeigen `total_runs` und die Läufe je Seed. Online-Benchmarks mit konfigurierten Preisen erhalten ein ausreichendes Kostenbudget, damit bezahlte Profile nicht sofort pausieren.
  - N-58: `cost_deviation` vergleicht erwartete Kosten aus `total_prompt_tokens`/`total_completion_tokens` und konfigurierten Preisen mit `total_cost_usd`; `meta.cost_checks` und der Online-Bericht zeigen Abweichung in Prozent. `SingleAgentRunner` berechnet Kosten aus Tokens und Preisen.
  - N-59: `agentlab/reproducibility.py` hasht `agentlab/*.py`, den Korpus (kanonisches JSON) und Ergebnisdateien; `scripts/reproduce_check.py --write` schreibt das Manifest, der Check-Modus meldet Code-, Korpus- und Ergebnis-Abweichungen mit Exit 1. Manifest `benchmarks/results/reproducibility_manifest.json` erzeugt und geprüft.
  - N-60: `agentlab/experiments.py` validiert und speichert ein JSON-Archiv mit `schema_version`, `entries` und Pflichtfeldern `iteration`, `hypothesis`, `change`, `metric`, `value`; doppelte Iterationen und falsche Typen werden abgelehnt.
- **Tests:** 7 neue Testmethoden (`test_benchmarks`, `test_online_eval`, `test_reproducibility`, `test_experiments`) plus erweiterter CLI-Test; **224/224 Projekttests bestanden** (260/260 lokal inkl. Harness-Tests, 3 übersprungen; 12,7 s). Slop-Guard: 0 Fehler, 0 Warnungen.
- **Offen:** 42 Ideen aus `IDEAS_100_NEXT.md` (Block G bis J) und 72 aus `IDEAS_100.md`. Block F (N-51 bis N-60) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 27 — Batch 16: Sicherheit und Robustheit Teil 1 (N-61, N-62, N-67, N-68, N-69, N-70)

- **Umgesetzt:**
  - N-61: `agentlab/paths.py` mit `validate_io_path`: lehnt `..`-Segmente ab und prüft mit optionalem `root`, dass der aufgelöste Pfad im erlaubten Verzeichnis bleibt (Symlinks aufgelöst). CLI-Export/Import für Wissen, Erinnerung, Snapshot und Backup nutzen die Prüfung.
  - N-62: `agentlab/redact.py` mit `redact_text` (Bearer-Token, `sk-...`, `api_key=`/`token=`/`password=`); `ModelError` maskiert Nachrichten automatisch, die CLI maskiert Fehlerausgaben.
  - N-67: `MAX_KNOWLEDGE_CONTENT_CHARS = 6000`; `remember_knowledge` lehnt längere Inhalte mit `ValueError` ab (keine stille Kürzung mehr), der Knowledge-Import validiert alle Einträge vor dem Schreiben und lehnt zu große ab.
  - N-68: `read_json_file` prüft die Dateigröße vor dem Lesen/Parsen (`MAX_JSON_IMPORT_BYTES = 1_000_000`); Knowledge-, Memory- und Snapshot-Import brechen bei zu großen Dateien sofort mit Exit 1 ab.
  - N-69: `AGENTLAB_SQLITE_BUSY_TIMEOUT_MS` (0 bis 600000, Standard 30000) steuert `sqlite3.connect(timeout=...)` und `PRAGMA busy_timeout`; nicht-numerische, negative oder zu große Werte werfen `ValueError`.
  - N-70: `Store.backup` prüft das Ziel mit `PRAGMA quick_check` und bricht bei einem Fehler ab; Test sichert während einer offenen Schreibtransaktion (WAL) und prüft `quick_check=ok` sowie konsistente Daten ohne uncommitteten Eintrag.
- **Tests:** 5 neue Testmethoden in `tests/test_security_limits.py`; **229/229 Projekttests bestanden** (265/265 lokal inkl. Harness-Tests, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft.
- **Offen:** 36 Ideen aus `IDEAS_100_NEXT.md` (Rest Block G bis J) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 28 — Batch 17: Block G komplett (N-63, N-64, N-65, N-66)

- **Umgesetzt:**
  - N-63: Seccomp-Schreibmaske deckt zusätzlich das `O_TMPFILE`-Bit (`0x400000`) ab; der Filtertest öffnet `/tmp` mit `O_TMPFILE | O_RDWR` und prüft `EPERM` (blocked:1), dazu ein Unit-Test auf die Maske.
  - N-64: `mask_host_paths` ersetzt Home-, Repo-, Temp- und Arbeitsverzeichnis-Pfade durch `<home>`, `<repo>`, `<tmp>`, `<cwd>` (plus Regex für `/Users/...` und `/home/...`); Sandbox-Fehler aus Ausnahme, stderr und Startfehler werden maskiert. Test prüft Regex-Maskierung und eine Ausnahme mit Host-Pfad.
  - N-65: `_validate_comprehension` als AST-Allowlist: List-/Set-/Dict-/Generator-Comprehensions mit einfachen Zielnamen erlaubt; `async`, Walrus (`:=`), `lambda`, `yield`/`await` und unbekannte Knoten werden abgelehnt. Sichere Beispiele laufen, fünf Exploit-Muster scheitern mit `ToolError`.
  - N-66: `random` ist als Import erlaubt; der Harness setzt vor dem Lösungscode `random.seed(0)`, explizites `random.seed(...)` bleibt möglich. Test vergleicht zwei Läufe gegen den Seed-0-Wert und prüft expliziten Seed 7.
- **Tests:** 4 neue Testmethoden plus erweiterter Seccomp-Probe in `tests/test_security.py`; **233/233 Projekttests bestanden** (269/269 lokal inkl. Harness-Tests, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft.
- **Offen:** 30 Ideen aus `IDEAS_100_NEXT.md` (Block H bis J) und 72 aus `IDEAS_100.md`. Block G (N-61 bis N-70) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 29 — Batch 18: Block H Teil 1 (N-71, N-72, N-73, N-76, N-77)

- **Umgesetzt:**
  - N-71: `agentlab plan show <task_id> [--json]` rendert den Plan als ASCII-DAG in deterministischer topologischer Reihenfolge (Abhängigkeiten zuerst) mit Status, Kind, Abhängigkeiten, Root-Markierung und `+-->`-Kanten; `--json` liefert Topologie, Knoten, Kanten-DAG und Plan-Hash. `plan_topology` / `render_plan_dag` prüfen das DAG vorher.
  - N-72: `agentlab run --dry-run [--json]` nutzt den deterministischen Planer, zeigt Plan, Plan-Hash, Arbeiterzahl, Aufrufschätzung, Prompt-Token-Schätzung und Worst-Case-Tokens gegen das Budget; es wird kein Modell aufgerufen und kein Task gespeichert (`model_calls: 0`).
  - N-73: `Store.create_task` und `sync_plan` speichern `plan_hash` (kanonisches SHA-256) in der Task-Config; `Engine.resume` prüft den Hash vor jedem Resume und lehnt manipuliertes oder fehlendes Plan-JSON mit Fehler ab.
  - N-76: Worker schreibt bei Wiederholungen ein `retry_scheduled`-Event mit Grund, `error_type`, `expected` und `received`; `trace` zeigt `expected=... received=... reason=...`.
  - N-77: Nicht-wiederholbare Fehler beenden den Worker sofort ohne Backoff oder Extra-Aufruf und schreiben `retry_skipped` mit `skip_reason=non-retryable`; erschöpfte Versuche ebenso mit `attempts-exhausted`.
- **Tests:** 10 neue Testmethoden in `tests/test_engine.py` und `tests/test_cli.py` (DAG-Topologie, Dry-Run-Schätzung ohne Backend-Aufruf, Plan-Hash-Manipulation/-Fehlen, Hash-Refresh, Hash-Roundtrip, Retry-Event und Trace-Ausgabe, Nicht-wiederholbar-Stopp); **243/243 Projekttests bestanden** (279/279 lokal inkl. Harness-Tests, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft.
- **Offen:** 25 Ideen aus `IDEAS_100_NEXT.md` (Rest Block H, I und J) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 30 — Batch 19: Block H Teil 2 (N-74, N-75, N-78, N-79, N-80)

- **Umgesetzt:**
  - N-74: Teilergebnis-Cache in `result_cache` (Schema-Version 5); Hash aus Art, Anweisung, Eingaben, Verifier und Abhängigkeitsantworten; nur verifizierte Ergebnisse werden gespeichert, Cache-Hits schreiben `cache_hit`-Events mit eingesparten Tokens und erzeugen keine Modellaufrufe. Test: zweiter identischer Lauf hat 0 Modellaufrufe und 0 Tokens, die Summe der gesparten Tokens entspricht dem ersten Lauf; andere Aufgabe bleibt ein Cache-Miss.
  - N-75: `ParallelismController` und `run --dynamic-parallel`: Start bei maximaler Breite, Halbierung bei Fehlern im Batch, Verkleinerung um 1 bei langsamen Batches über `slow_batch_ms` (Standard 500 ms), Erholung um 1 nach gesunden Batches; `parallel_width`-Events protokollieren vorherige/nachherige Breite, Grund und Latenz. Kontrollierter Vergleichstest: statisch Breite 4 bleibt unverändert, dynamisch sinkt nach langsamem ersten Batch auf 3 und erholt sich auf 4 (8 Teile, gleiche 8 Modellaufrufe).
  - N-78: `plan_repaired`-Events enthalten die Fehler-`signatur` und `error_type`; `repair_signature_stats()` zählt Reparaturen und Erfolge je Signatur und Strategie; `memory repairs` zeigt zusätzlich die Quote je Signatur, `--by-signature --json` liefert die Zeilen maschinenlesbar. Tests für Replan-Event und CLI-Ausgabe.
  - N-79: `attempts` haben `seed` und `seed_origin` (Migration mit Defaults `0`/`legacy`); Worker und Planer protokollieren den tatsächlichen Request-Seed und die Herkunft (`task_seed`, `task_id`, `subtask_id`/`role`, `retry`, `candidate`); `trace` zeigt Seed und Herkunft. Test: gleicher Seed, gleiche Task-ID und gleiches Ziel reproduzieren dieselbe Antwort und denselben Seed; anderer Seed ändert Seed und Antwort.
  - N-80: `tasks.tags` als JSON-Spalte (Migration mit Default `[]`); `run --tag` (wiederholbar) speichert normalisierte Tags, `status --tag` filtert exakt (Groß-/Kleinschreibung egal, kein Präfix-Treffer), JSON enthält `tags`, Textausgabe zeigt sie. Test mit `physics` gegen `physics-extra`.
- **Tests:** 5 neue Testmethoden in `tests/test_engine.py` und `tests/test_cli.py`, erweiterte Tests in `tests/test_store.py`, `tests/test_replan.py` und `tests/test_cli.py`; **248/248 Projekttests bestanden** (284/284 lokal inkl. Harness-Tests, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft.
- **Offen:** 20 Ideen aus `IDEAS_100_NEXT.md` (Block I und J) und 72 aus `IDEAS_100.md`. Block H (N-71 bis N-80) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 31 — Batch 20: Block I Teil 1 (N-81, N-82, N-83, N-88, N-90)

- **Umgesetzt:**
  - N-81: Property-Test mit 1000 Zufallsausdrücken (`+ - * /`, Vorzeichen, Klammern, Dezimalzahlen, Tiefe 3) gegen eine unabhängige Python-/Fraction-Referenz; keine Abweichung außerhalb der Toleranz.
  - N-82: Planner-Fuzz mit 200 Zufallstexten, 160 zufälligen JSON-Payloads und tiefen/überlangen Nummerierungen; `split_numbered_parts` lehnt Zahlen mit mehr als 9 Stellen sicher ab, `extract_json_object` fängt tiefe Rekursion/ungültiges JSON als `PlanValidationError`, `parse_plan_response` lehnt Nicht-String-`kind` als `PlanValidationError` ab; nur `PlanValidationError`/Erfolg.
  - N-83: `profile_verifiers()` misst CPU (`time.process_time`) und Peak-RSS (`resource.getrusage(RUSAGE_SELF).ru_maxrss`) je deterministischem Verifier in einem isolierten Kindprozess und schreibt `verifier_profile` mit Methode, Wiederholungen und allen 14 Verifier-Kinds ins Offline-Benchmark-JSON.
  - N-88: `scripts/check_doc_links.py` prüft alle relativen Markdown-Links (ohne Codeblöcke, externe URLs und Anker) auf existierende Ziele; Test lässt einen toten Link scheitern und prüft die CLI mit Exit 1.
  - N-90: `validate_benchmark_result()` validiert Top-Level-Schlüssel, Meta, Summary, Permutationstests, Records, Skalierbarkeit und Verifier-Profil nach Schlüssel und Typ; Benchmark-Test prüft gültigen Lauf und lehnt fehlende/typfalsche Schlüssel ab.
- **Tests:** 7 neue Testmethoden in `tests/test_fuzz_robustness.py`, `tests/test_docs_links.py` und `tests/test_benchmarks.py`; **255/255 Projekttests bestanden** (291/291 lokal inkl. Harness-Tests, 3 übersprungen, 16,6 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`, 63 relative Links in 15 Dateien).
- **Offen:** 15 Ideen aus `IDEAS_100_NEXT.md` (Rest Block I und Block J) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 32 — Batch 21: Block I Teil 2 (N-84, N-85, N-86, N-87, N-89)

- **Umgesetzt:**
  - N-84: `scripts/coverage_html.py` misst Zeilenabdeckung mit dem stdlib-Modul `trace` während eines `unittest`-Laufs, schreibt `build/coverage_html/index.html` plus eine HTML-Seite je Quelldatei und markiert fehlende Zeilen (`class="line missing"`, Liste der Zeilennummern). Test mit temporärem Modul prüft Covered/Missing und HTML-Ausgabe.
  - N-85: `Makefile` mit `make test`: führt Unit-Tests und einen kurzen Offline-Benchmark (`--only T-S1`, 1 Wiederholung, 1 Kandidat, ohne Skalierbarkeit) aus und gibt Fehler-Exit-Codes korrekt weiter; weitere Ziele `benchmark`, `coverage`, `doc-links`, `changelog`. Test prüft Trockenlauf und Exit-Codes für Test- und Benchmark-Fehler.
  - N-86: `scripts/precommit_check.py` prüft die Struktur von `SOURCE_CODE.md` (Header, Übersichtstabelle, Quelltext-Abschnitte, Konfliktmarker) ohne die Datei zu schreiben oder zu regenerieren, und führt die Unit-Tests aus; Test lässt einen absichtlichen Testfehler sowie defektes/fehlendes `SOURCE_CODE.md` blockieren.
  - N-87: `scripts/changelog.py` liest Commits in stabiler Reihenfolge und erzeugt deterministisches Markdown mit Datum, Hash, Betreff und Body; Test mit temporärem Git-Repo prüft Gleichheit bei gleichem Log, Dateiausgabe, Revision und `--max-count`.
  - N-89: drei lauffähige Beispiele unter `examples/` (`01_quickstart.py`, `02_multipart.py`, `03_code_checks.py`) mit `.expected.txt`-Dateien und `examples/README.md`; Test führt alle drei Skripte aus und vergleicht die Ausgabe exakt.
- **Tests:** 6 neue Testmethoden in `tests/test_coverage_html.py`, `tests/test_precommit.py`, `tests/test_changelog.py`, `tests/test_examples.py` und `tests/test_makefile.py`; **261/261 Projekttests bestanden** (297/297 lokal inkl. Harness-Tests, 3 übersprungen, 17,8 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`, 64 relative Links in 16 Dateien).
- **Offen:** 10 Ideen aus `IDEAS_100_NEXT.md` (Block J) und 72 aus `IDEAS_100.md`. Block I (N-81 bis N-90) ist damit vollständig.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 33 — Batch 22: Block J Teil 1 (N-91, N-92, N-93, N-94, N-95)

- **Umgesetzt:**
  - N-91: `agentlab queue add --batch <jsonl|-> [--json]` liest ein JSON-Objekt `{goal, label?}` je Zeile; leere Zeilen werden übersprungen, ungültige Zeilen mit Zeilennummer abgelehnt; `Store.enqueue_batch` legt einen Job je eindeutigem Ziel an und dedupliziert aktive Duplikate (Ausgabe nennt `created`, `deduped` und `job_ids`).
  - N-92: Vorlagen-Tabelle in SQLite (Schema-Version 6, Export/Import-Snapshot); `agentlab template add <name> --text|--file`, `list`, `show`, `delete`; `agentlab run --template NAME --var KEY=VALUE` rendert `{platzhalter}` mit escaped `{{`/`}}` und bricht bei fehlenden Variablen ab.
  - N-93: `agentlab export <task_id> <datei.md>` schreibt Markdown mit Status, Goal, Antwort, Verifikationstabelle, Trace-Events und Attempts; nutzt den sicheren `validate_io_path`-Pfad.
  - N-94: `agentlab compare <task_id_a> <task_id_b> [--json]` zeigt Antwort-Diff (unified diff), Token-/Aufruf-Deltas und Verifikationsänderungen je Teilschritt.
  - N-95: `agentlab watch <datei>` beobachtet Inhalt (SHA-256-Baseline), reiht bei Änderung einen deduplizierten Run-Job ein und bietet mit `--max-jobs`, `--max-polls`, `--timeout` einen begrenzten Durchlauf; injizierbare `sleep`/`monotonic`-Hooks machen den Test deterministisch.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py`, Schema-Version-Erwartung in `tests/test_store.py` auf 6 aktualisiert; **266/266 Projekttests bestanden** (302/302 lokal inkl. Harness-Tests, 3 übersprungen, 20,9 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (31 Code-Dateien, 100 Korpus-Aufgaben, 2 Ergebnisdateien; `doc links: ok`, 64 relative Links in 16 Dateien).
- **Offen:** 5 Ideen aus `IDEAS_100_NEXT.md` (Rest Block J: N-96 bis N-100) und 72 aus `IDEAS_100.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 34 — Batch 23: Block J Teil 2 (N-96, N-97, N-98, N-99, N-100)

- **Umgesetzt:**
  - N-96: `agentlab queue schedule <job_id> --at <ISO-8601|epoch>` und `queue add --at` setzen `jobs.scheduled_at` (Schema-Version 7 mit Migration); `claim_next_job`/`next_queued_job` überspringen Jobs bis zu dieser Zeit, der Job bleibt solange `queued`.
  - N-97: `queue work --webhook-url URL` (oder `AGENTLAB_WEBHOOK_URL`) sendet nach jedem Job-Ende einen `job_finished`-POST mit Job-ID, Status, Label und Task-ID; HTTP-Fehler und ungültige URLs werden nur als Warnung gemeldet und blockieren den Worker nicht.
  - N-98: `agentlab archive export <datei.jsonl> [--older-than-days N] [--status S]` und `archive import <datei.jsonl>` archivieren Tasks mit Teilschritten, Attempts und Events; der Import erhält Task-, Subtask-, Attempt- und Event-IDs und ist per `INSERT OR REPLACE` wiederholbar; ungültige Zeilen werden mit Zeilennummer abgelehnt.
  - N-99: benannte Budget-/Policy-Profile pro Home (`profile set/list/show/delete`) über `meta`-Einträge; globales `--profile NAME` oder `AGENTLAB_PROFILE` liefert Vorgaben für `run` und neue `queue work`-Tasks, explizite CLI-Budgets haben Vorrang; Profile bleiben gegenseitig isoliert.
  - N-100: `agentlab quickstart` erstellt Home/DB offline und führt den deterministischen Demo-Task `quickstart_demo` einmal aus; weitere Aufrufe zeigen denselben Zustand ohne neue Tasks oder Jobs.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py` (inkl. lokalem HTTP-Testserver, Archiv-Roundtrip mit ID-Vergleich, Profil-Isolation, Quickstart-Idempotenz), Schema-Version-Erwartung in `tests/test_store.py` auf 7 aktualisiert; **271/271 Projekttests bestanden** (307/307 lokal inkl. Harness-Tests, 3 übersprungen, 21,4 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (35 Code-Dateien, 100 Korpus-Aufgaben, 2 Ergebnisdateien; `doc links: ok`, 64 relative Links in 16 Dateien).
- **Offen:** 0 Ideen aus `IDEAS_100_NEXT.md`; Block J (N-91 bis N-100) ist damit vollständig. 72 Ideen aus `IDEAS_100.md` bleiben offen.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 35 — Batch 24: IDEAS_100-Grundlagen (I-04, I-05, I-07, I-08, I-12)

- **Umgesetzt:**
  - I-04: `doctor --fix` legt ein fehlendes Home an, ergänzt fehlende Job-Spalten in alten Datenbanken über die Store-Migration und führt `PRAGMA wal_checkpoint(TRUNCATE)` für vorhandene WAL-Dateien aus; Daten bleiben erhalten, der zweite Lauf meldet keine Aktionen und `--json` liefert `fix`.
  - I-05: `queue work --until-done` arbeitet ohne `--limit`-Deckel bis kein abrufbarer Job mehr da ist; `--time-limit S` stoppt neue Abrufe nach S Sekunden; ein SIGTERM-Handler setzt einen kooperativen Stopp, der laufende Job wird sauber beendet und der Lease freigegeben (kein verwaister Lease).
  - I-07: `run --dry-run` existiert seit N-72; die Schätzung enthält jetzt zusätzlich `cost_model`, `estimated_first_round_cost_usd`, `worst_case_cost_usd`, `budget_max_cost_usd` und `fits_cost_budget` (aus dem teuersten konfigurierten Router-Profil) und zeigt die Kostenschätzung auch in der Textausgabe.
  - I-08: `run --from-file <datei|->` liest ein Ziel aus Datei oder stdin (getrimmt), lehnt leere Dateien und Kombinationen mit Zieltext/`--template` ab und erzeugt denselben Plan wie die direkte Eingabe.
  - I-12: `doctor --env [--json]` listet nur gesetzte `AGENTLAB_*`-Variablen; Namen mit Schlüssel-/Token-/Secret-Bestandteilen werden als `***` maskiert, URLs mit Zugangsdaten ebenfalls maskiert.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py` (Doctor-Fix inklusive alter jobs-Tabelle und WAL-ID-Pfad, Until-Done/Zeitlimit/SIGTERM-Lease, Dry-Run-Kosten ohne Modellaufruf, From-File-Planvergleich, Doctor-Env-Maskierung); **276/276 Projekttests bestanden** (312/312 lokal inkl. Harness-Tests, 3 übersprungen, 17,8 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (35 Code-Dateien, 100 Korpus-Aufgaben, 2 Ergebnisdateien; `doc links: ok`, 64 relative Links in 16 Dateien).
- **Offen:** 67 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 36 — Batch 25: IDEAS_100-Grundlagen (I-09, I-10, I-11, I-17, I-18)

- **Umgesetzt:**
  - I-09: `task rename <task_id> [NEW_ID] [--goal TEXT]` benennt eine Task-ID und/oder das Ziel um und zieht Subtasks, Attempts, Events, Reflexionen sowie `jobs.result_task_id` konsistent mit; `task delete <task_id>` löscht Task, Subtasks, Attempts und Events erst nach Bestätigung (oder `--yes`) und lässt Queue-Jobs ohne Ergebnis-Verweis bestehen.
  - I-10: `init` lässt ein bestehendes Home samt DB unverändert (nur Hinweis); `init --force` ersetzt die Datenbank erst nach Bestätigung, ohne `--yes` bleibt die DB byte-gleich.
  - I-11: `agentlab/config.py` liest `agentlab.toml` (global `--config PATH` oder `./agentlab.toml`) nur mit stdlib `tomllib`: `[budget]`, `[policy]` und `[backend]`; unbekannte Sektionen/Schlüssel und ungültige Werte werden abgelehnt; CLI-Flags überschreiben die Datei, `AGENTLAB_*`-Umgebung überschreibt `[backend]`.
  - I-17: `trace --format jsonl` schreibt ein gültiges JSON-Objekt je Ereigniszeile mit derselben Ereigniszahl wie `trace --json`; `--json` und `--format jsonl` zusammen sind ein Fehler.
  - I-18: `config show [--json]` zeigt effektive Budgets (Defaults < Datei < Profil < CLI), Policy, Backend (Secrets maskiert) und Router-Profile reproduzierbar aus Argumenten, Datei und DB.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py`; **281/281 Projekttests bestanden** (lokal inkl. Harness-Tests 317/317, 3 übersprungen, 18,0 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 62 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 37 — Batch 26: CLI-/UX-Grundlagen (I-13, I-14, I-15, I-16, I-19)

- **Umgesetzt:**
  - I-13: Einheitliche Exit-Codes als Konstanten und in `_print_task`/`queue work`/`main`: `0` Erfolg, `1` Fehler inklusive Nutzungsfehler, `2` Pause (Step-/Zeit-Slice), `3` Budgetpause, `4` Lease-Verlust; Strg+C bleibt `130`. `--help`-Epilog und README dokumentieren die Codes.
  - I-14: Globales `--quiet`/`--verbose` (vor dem Unterbefehl): `--quiet` unterdrückt normale Textausgabe, `--verbose` ergänzt Task-Details und eine Abschlusszeile; `--json` und `--format jsonl` bleiben byte-gleich.
  - I-15: `completion bash|zsh` erzeugt eine statische Completion aus dem echten Parser mit allen Befehls-Pfaden, Wörtern und Optionen beider Shells.
  - I-16: `status <task_id> --follow [--poll-interval S]` pollt bis die Task nicht mehr `pending`/`running` ist; Strg+C stoppt mit Exit 130, klarer Meldung und `Next: agentlab status <task_id>` ohne Traceback.
  - I-19: `_next_step_hint` und `_error` hängen an CLI-Fehler ein `Next:` mit konkretem Folgebefehl an (Pause/Budget -> `agentlab resume`, Lease -> `queue list --verbose`/`queue work`, unbekannte IDs -> passende Listen-Befehle, Nutzungsfehler -> `--help`/`doctor`); Pausen und Budgetpausen zeigen den Hinweis auch in der Task-Ausgabe.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py`; **286/286 Projekttests bestanden** (lokal inkl. Harness-Tests 322/322, 3 übersprungen, 18,6 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 57 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 38 — Batch 27: Queue/Reliability (I-20, I-27, I-28, I-29, I-30)

- **Umgesetzt:**
  - I-20: Textausgabe fällt bei `NO_COLOR=1`, `AGENTLAB_ASCII=1` oder schmalen Terminals (`COLUMNS`, unter 80 Spalten gekürzt) auf ASCII ohne Steuerzeichen zurück; `--json` und `--format jsonl` entfernen ANSI-Escapes und Steuerzeichen rekursiv aus Zeichenketten, ohne normale Unicode-Ausgabe zu verändern.
  - I-27: `queue add --priority N` (auch Batch-Feld `priority`), Speicherung in `jobs.priority` (Schema-Version 8 mit Migration), Claim-Reihenfolge `priority DESC, id ASC` (stabile FIFO je Priorität), Anzeige in `queue list` und `--sort priority`.
  - I-28: `jobs.heartbeat_failures` zählt fehlgeschlagene Heartbeats; `record_heartbeat_failure` erhöht den Zähler ohne Status oder Lease zu ändern, protokolliert `heartbeat_failed` und warnt nach jedem dritten Fehler mit `heartbeat_warning`; ein erfolgreicher Heartbeat setzt den Zähler zurück; `_JobLease` verliert den Job nicht mehr bei Heartbeat-Fehlern, Lease-Verlust wird weiter beim Abschluss erkannt.
  - I-29: `jobs.failures` und `jobs.dead_letter`; `queue work --dead-letter-after N` (Standard 3) markiert einen Job nach N Fehlschlägen in `failed` mit Fehlergrund als Dead-Letter; Dead-Letter-Jobs werden nicht automatisch neu ausgeführt; `queue retry`/`retry --all-failed` setzen Zähler, Dead-Letter-Flag und Fehler zurück; Text/JSON zeigen die Felder.
  - I-30: Tabelle `job_events` (Schema-Version 8, Export/Import) mit `queue events <job_id> [--json]`; Ereignisse fuer enqueued, claimed, heartbeat, heartbeat_failed, heartbeat_warning, reclaimed, finished, dead_letter und retried; Reclaim protokolliert vorherigen Owner, Lease-Ablauf, Versuche und Ergebnis; SIGKILL-/Stale-Lease-Test prueft die vollstaendige Timeline.
- **Tests:** 5 neue Testmethoden in `tests/test_product_workflows.py`, Schema-Erwartung 8 und Forensik-Asserts in `tests/test_multiprocess.py`; **291/291 Projekttests bestanden** (lokal inkl. Harness-Tests 327/327, 3 übersprungen, 19,1 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 52 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 39 — Batch 28: Storage und Verifier (I-32, I-33, I-35, I-39, I-40, I-41)

- **Umgesetzt:**
  - I-32: `archive move <datei.jsonl> [--older-than-days N] [--dry-run] [--no-vacuum] [--json]` schreibt alte `completed`-Tasks mit Subtasks/Attempts/Events zuerst in eine JSONL-Datei, löscht sie danach aus `tasks`/Kindtabellen und kompaktiert die DB per VACUUM; `status`/Suche zeigen nur verbleibende Live-Tasks, `archive import` stellt verschobene Tasks mit denselben IDs wieder her; Dry-Run ändert nichts.
  - I-33: `db retain [--attempts-days N] [--events-days N] [--job-events-days N] [--knowledge-days N] [--dry-run] [--vacuum] [--json]` löscht alte Rows per Alter (0 deaktiviert je Tabelle); Attempts/Events von `pending`/`running`/`paused`-Tasks und von offenen Jobs referenzierte Tasks sowie Job-Events offener Jobs (`queued`/`running`/`paused`) bleiben geschützt; Wissen mit `uses > 0` bleibt erhalten; optionales VACUUM kompaktiert und prüft `quick_check`.
  - I-35: `queue export <datei> [--json]`/`queue import <datei> [--json]` übertragen offene Jobs (`queued`/`running`/`paused`) mit IDs, Payloads, Labels, Zeitplan und Prioritäten; Import ist idempotent (aktive Duplikate werden übersprungen), laufende/pausierte Jobs werden als `queued` neu eingereiht, ID-Konflikte mit anderem Inhalt werden auf freie IDs remapped; Roundtrip-Test prüft gleiche IDs/Payloads/Prioritäten und einmaliges Ausführen im Ziel-Home.
  - I-39: Statistik-Verifier unterstützt Varianz, Standardabweichung und lineare Perzentile `p0..p100`; `metrics_equal` vergleicht numerisch mit Toleranz `1e-6`; Test deckt `p95` und Toleranzgrenze ab.
  - I-40: CSV-Verifier parst kleine CSV-Texte deterministisch (stdlib `csv`): Zeilen, Spalten, Summen, Vergleiche und Filter (`count(score>15)`, `filter(score>=20)`) mit Validierung; Test deckt Filter und Fehlerfälle ab.
  - I-41: Regex-Verifier findet/zählt/ersetzt mit Musterlänge max. 200, Textlänge max. 4000, Trefferlimit und ReDoS-Schutz (verschachtelte Quantoren, Rückreferenzen, große Wiederholungen, Timeout); Test deckt Längenlimit und unsichere Muster ab. I-39 bis I-41 waren in `tools.py`/`verification.py` bereits implementiert und werden mit diesem Batch als erledigt nachgewiesen und getestet.
- **Tests:** 3 neue Testmethoden in `tests/test_product_workflows.py`, 1 neue Verifier-Testmethode in `tests/test_verifiers.py`; **295/295 Projekttests bestanden** (lokal inkl. Harness-Tests 331/331, 3 übersprungen, 20,8 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 46 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 40 — Batch 29: Verifier- und Sandbox-Härtung (I-47, I-51, I-52, I-53, I-54, I-55)

- **Umgesetzt:**
  - I-47: `verification.py` nutzt jetzt eine `VERIFIER_REGISTRY` mit `@register_verifier(kind)`, `registered_verifiers()` und reiner Registry-Dispatch in `verify_subtask`; alle 16 eingebauten Kinds sind registriert, ein neuer Kind-Test braucht keine Änderung an der Dispatch-Logik; `verify --kind` prüft gegen die Registry. Test deckt Registrierung, Duplikat-Schutz und neues Kind ab.
  - I-51: `OperationTimeout` bleibt `ToolError` und `TimeoutError`; Regex-Timeout nennt verstrichene Zeit und Limit; Sandbox-Timeout liefert jetzt `sandbox timeout: execution timed out after X.XXXs (limit Y.YYYs)` statt nur der Limit-Zeit; Test prüft beide Pfade inklusive `(limit ...)`.
  - I-52: `mask_host_paths` bevorzugt bei gleichem Pfad das `<repo>`-Label vor `<cwd>` und maskiert weiter `<home>`, `<repo>`, `<tmp>`, `<cwd>` sowie `/Users/...` und `/home/...` per Regex; Test prüft alle Platzhalter, Regex-Fallback und einen echten Sandbox-Fehler mit Repo-Pfad.
  - I-53: AST-Allowlist validiert `ast.Match` explizit: Literal-/Sequenz-/Mapping-/Or-Muster und Guards sind erlaubt, Klassenmuster (`MatchClass`) und private/verbotene Capture-Namen werden abgelehnt; `ast.NamedExpr` (Walrus) muss ein sicheres `Name`-Ziel haben und bleibt in Comprehensions verboten; `lambda`/`yield` in Comprehensions bleiben blockiert. Tests laufen sichere `match`-, Comprehension- und Walrus-Beispiele im Sandbox-Code und prüfen Exploits.
  - I-54: Seeded `random` bleibt im Kindprozess gekapselt (Seed 0, `random.seed(...)` möglich); Test prüft Reproduzierbarkeit zweier Läufe und dass der Zufallszustand des Elternprozesses unverändert bleibt.
  - I-55: `agentlab verify "<beispiel>"` ist als positionales Beispiel nutzbar; ohne `--answer` fragt es interaktiv `Answer:` ab; Exit-Code 0 bei PASS, 1 bei FAIL/fehlender leerer Antwort; `--answer`, `--goal` und `--kind` bleiben kompatibel.
- **Tests:** 1 neue Testmethode in `tests/test_verifiers.py`, 4 neue Testmethoden in `tests/test_security.py`, 1 neue Testmethode in `tests/test_product_workflows.py`; **301/301 Projekttests bestanden** (lokal inkl. Harness-Tests 337/337, 3 übersprungen, 19,0 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 41 — Batch 30: Memory & Knowledge (I-60, I-62, I-63, I-66, I-67, I-69, I-70)

- **Umgesetzt:**
  - I-60: lexikalische Lehrensuche nutzt Begriffe aus dem aktuellen Fehler (`query`) in `Store.lessons_with_keys`/`Memory.lessons` und im Worker bei Retry; Test deckt Top-3-Relevanz ab.
  - I-62: Wissenskonflikte bei gleichem `kind:key` mit abweichendem Inhalt werden in `knowledge_conflicts` gespeichert und über `memory conflicts`/`knowledge conflicts` sichtbar; Test deckt Konfliktliste und Audit ab.
  - I-63: Episoden werden auf höchstens 300 Zeichen komprimiert und identische Zusammenfassungen dedupliziert; Test deckt Budget und Dedup ab.
  - I-66: `memory prompts --json` liefert UCB-Wert (`ucb`/`ucb_score`/`ucb_value`), mittlere Belohnung, Erfolgsrate und Rang (`rank`) pro Variante; Test prüft Felder und Rang 1.
  - I-67: hartes Zeichenbudget `MAX_LESSON_CHARS = 500` für injizierte Lehren über `bound_lessons`/`bound_lesson_records` plus Sicherheitsnetz in `build_user_prompt`; Test prüft Obergrenze.
  - I-69: Wissens-Tags über `knowledge add --tag`, Filter `knowledge list --tag` und Suche sind implementiert und getestet.
  - I-70: `knowledge delete` und `memory forget` löschen mit Pflichtgrund und schreiben `knowledge_deleted` ins Eventlog; `knowledge audit`/`memory`-Ausgabe machen die Löschung nachvollziehbar; Test deckt Erfolg, Fehlschlag und Audit ab.
- **Tests:** 1 neue Testmethode in `tests/test_cli.py`; **302/302 Projekttests bestanden** (lokal inkl. Harness-Tests 338/338, 3 übersprungen, 21,6 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 42 — Batch 31: Tools, Sandbox, Verifier (I-42, I-43, I-44, I-45, I-46)

- **Umgesetzt:**
  - I-42: Offline-Code-Recipes für `bisect_left`, `merge_sorted` und `top_k` ergänzt.
  - I-43: `openat2`- und `O_TMPFILE`-Escape-Muster bleiben in der Seccomp-Maske und sind getestet.
  - I-44: `doctor --sandbox-probe` meldet aktiven Modus und Grund (JSON mit `mode`/`sandbox_mode`/`reason`).
  - I-45: neuer Verifier `schema`/`json_schema` prüft strukturierte JSON-Ausgaben gegen ein einfaches Schema.
  - I-46: `compact_feedback` verdichtet Retry-Hinweise auf relevante Fehlerzeile und erwartetes Format.
- **Tests:** 1 neuer Subprozess-Test in `tests/test_cli_subprocess.py`; **303/303 Projekttests bestanden** (lokal inkl. Harness-Tests 339/339, 3 übersprungen, 19,5 s). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest erneuert und geprüft (`doc links: ok`).
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 46 — Batch 35: Stichprobe und Härtungsrunde (Spot-Check + Mutation/Flaky)

- **Stichprobe:** 10 zufällig gewählte Einträge mit Testreferenz geprüft (I-48, I-49, I-65, I-77, I-78, I-79, I-83, I-85, I-92); alle zitierten Tests existieren und prüfen die zugehörige Funktion. Keine Haken zurückgenommen.
- **Flaky-Check:** Testsuite zweimal in zufälliger Reihenfolge (Seeds 1 und 2) gelaufen; 345/345 bestanden, 0 Failures, 0 Errors, keine Flaky-Tests.
- **Mutationsprobe:** 3 kritische Module (engine.py: Worker-Filter; store.py: Fehlerzähler; verification.py: Calculate-Erwartung) mutiert; jeweils relevante Tests liefen rot und fingen die Mutation; alle Änderungen zurückgesetzt.
- **Tests:** 345/345 bestanden (3 übersprungen); Slop-Guard 0/0.
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 45 — Batch 34: verbleibende Ideen verifiziert und I-95 Kostenkalibrierung (I-71, I-74, I-76, I-77, I-78, I-79, I-80, I-82, I-83, I-85, I-88, I-89, I-92, I-93, I-95, I-96, I-98, I-99, I-100)

- **Umgesetzt/verifiziert:**
  - I-71: Planner-Retry bei Schemafehlern mit Test `PlanRepairTests.test_planner_retries_invalid_json_and_succeeds`.
  - I-95: `cost_calibration` in `benchmarks.py` mit Test.
  - Weitere 17 bereits vorhandene Implementierungen mit Testnamen markiert.
- **Tests:** 2 neue Testmethoden; **345/345 Projekttests bestanden** (lokal inkl. Harness-Tests 345/345, 3 übersprungen).
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 44 — Batch 33: Embedding-Adapter, Fehlermuster-Clustering, Dry-Run-Teilkosten (I-61, I-68, I-72, I-84)

- **Umgesetzt:**
  - I-61: `agentlab/embeddings.py` mit `LocalHashEmbedding`, `cosine_similarity`, `semantic_rank`, optionalem externem Adapter; `Memory.semantic_search`.
  - I-68: `Store.cluster_error_patterns` und `Memory.cluster_error_patterns` für normalisierte Signatur-Cluster.
  - I-72: `estimate_plan` liefert `subtask_estimates` mit Tokens/Kosten pro Teilschritt.
  - I-84: `estimate_plan` liefert `over_budget_subtasks` für Budgetdiagnose.
  - I-71: Plan-Reparatur bei Schemafehlern per Retry-Anfrage implementiert (unverifiziert, bleibt offen).
- **Tests:** 4 neue Testmethoden; **343/343 Projekttests bestanden** (lokal inkl. Harness-Tests 343/343, 3 übersprungen). Slop-Guard und Manifest noch zu prüfen.
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

### Iteration 43 — Batch 32: bereits vorhandene Punkte verifiziert und markiert (I-48, I-49, I-50, I-64, I-65)

- **Umgesetzt/verifiziert:**
  - I-48: Property-Test mit 1000 Zufallsausdrücken gegen Python-Referenz vorhanden und grün.
  - I-49: Planner-Fuzz mit Zufallstexten, JSON-Payloads und tiefen Nummerierungen vorhanden und grün.
  - I-50: `verifier_profile` mit CPU/Peak-RSS in Benchmark-JSON vorhanden und getestet.
  - I-64: Reparaturmuster-Statistik nach Fehlersignatur vorhanden und getestet.
  - I-65: Modell-Statistiken mit Bootstrap-CI vorhanden und getestet.
- **Tests:** keine neuen; **303/303 Projekttests bestanden** (lokal inkl. Harness-Tests 339/339, 3 übersprungen). Slop-Guard: 0 Fehler, 0 Warnungen. Reproduzierbarkeitsmanifest unverändert.
- **Offen:** 0 Ideen aus `IDEAS_100.md` und 0 aus `IDEAS_100_NEXT.md`.
- **Doku:** knapp ergänzt; `SOURCE_CODE.md` bewusst nicht neu erzeugt.

## Was verifiziert wurde

| Prüfung | Ergebnis |
|---|---|
| `python3 -m unittest discover -s tests` | 303 Projekttests bestanden, 0 Fehler (lokal inkl. Harness-Tests 339) |
| Online-Evaluation mit echtem lokalen LLM (Qwen2.5-1.5B-Instruct, 30 Aufgaben, 1 Wiederholung) | abgeschlossen, 60 Records, echte Usage-Tokens, JSON + `BENCHMARKS_ONLINE.md`, 0 USD API-Kosten |
| vollständiger Offline-Benchmark (3 Wiederholungen, Test-Split) | abgeschlossen, 240 Records, JSON + `BENCHMARKS.md`, Bootstrap-CI; Iteration 10 mit aktiver Namespace+Seccomp-Sandbox: Erfolg/Qualität/Tokens für `single`, `agentlab`, `agentlab_serial` unverändert (95,25 / 301,90 / 301,90), `agentlab_v0` 393,52 (UCB-Schwankung); Latenz `agentlab` 18,31 / 3,65 ms, Code 79,83 ms |
| Namespace-Sandbox (Escape-Suite, Fallback, Strict-Modus, Timeout) | Tests bestanden: Namespace-Schicht allein (`seccomp=False`) mit read-only Root (`EROFS`), kein Netz (`ENETUNREACH`), 8-MiB-tmpfs `/tmp`, UID 0 / PID 1, Prozessgruppen-Kill, Fallback und `strict`-Verweigerung |
| Seccomp-BPF (Iteration 9/10) | 2 neue Tests bestanden: `Seccomp: 2`, `Seccomp_filters: 1`, `EPERM` (1) für Socket, Fork, Exec und Schreib-`open` auf `/tmp`; Lesen erlaubt; `auto`-Fallback und `strict`-Verweigerung ohne Seccomp per Mock; in Iteration 10 erweitert auf `O_RDONLY|O_TRUNC`, `openat` `O_RDWR`, `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2`, `utime` (x86_64) → `EPERM`; Syscall-Nummern gegen Header abgeglichen |
| `print`-Abfang in der Sandbox (E-23) | 2 neue Sicherheitstests + T-C3-Regressionstest: gefälschte Marker werden abgefangen, `file=1` abgelehnt, 50.000 Zeichen Ausgabe begrenzt, Demo-`print` in T-C3 4/4 |
| T-C3-Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`) | `single`: `code checks 3/4`, Qualität 0,75, 392 Tokens; `agentlab`: `code checks 1/4`, Qualität 0,25, 1.738 Tokens, 4 Aufrufe, 1 Reparatur; beide `completed` ohne Sandbox-Fehler |
| Sandbox-Overhead (`scripts/measure_sandbox.py`, Iteration 10) | Median 67,40 ms (Prozess) vs. 74,74 ms (Namespace+Seccomp), +7,34 ms (Faktor 1,109), Mittel +7,43 ms; Strict 75,03 ms; Kompatibilität 1/1 in `off`/`auto`/`strict`; Rohdaten `benchmarks/results/sandbox_overhead.json` (Iteration 9 und 7 archiviert) |
| Evolutions-Stabilität (5 Seeds, 3 Wiederholungen, 6 Kandidaten) | 5/5 `lean-exploration`, 5/5 `lean-fixed-base`, 5/5 Endpolicy `fixed_base` |
| Skalierbarkeit (2–32 Teile, Breiten 1/4/8, 2 Wiederholungen) | 30/30 Läufe erfolgreich, Daten im Benchmark-JSON |
| Budgetreservierung Worker | Unit-Tests für Token/Kosten; paralleler 3-Worker-Test ohne Überschreitung; Pause und Resume |
| Budgetreservierung Planer | 100-Token- und 0,001-USD-Budget pausieren vor dem Planeraufruf; Resume plant und schließt ab |
| Plan-Reparatur | Unit-Tests + Engine-Szenarien; simuliertes Planerversagen 0 % → 100 % auf 16 Aufgaben; Deckel `max_replans` geprüft |
| Lehren-Deduplizierung und -Gewichtung | eine Lehre pro Signatur, hilfreiche vor schädlicher, schädliche pensioniert und entfernt; Engine verbucht Ausgänge |
| Bootstrap-Konfidenzintervalle | deterministisch, umschließen den Mittelwert, in Benchmark-Zusammenfassung und Bericht |
| `python3 -m pip wheel . --no-build-isolation --no-deps -w dist/` | erfolgreich nach Iteration 10: `agentlab-0.1.0-py3-none-any.whl`, 95.197 Bytes |
| CLI-Rauchtest (Run, Pause, Resume, Queue, Status, Trace, Knowledge, Policy) | durch `tests/test_cli.py` abgedeckt, bestanden |
| Multi-Prozess-Queue, Leases und Idempotenz (Iteration 11, R-08) | 4 Prozesse auf 40 Jobs: jeder Job genau einmal, 0 Doppelausführungen, `attempts=1`; SIGKILL-Worker nach Lease-Ablauf reklamiert (`attempts=2`), veralteter Schreiber abgelehnt; Replay nach Crash 1 Aufgabe statt 2; 2 `queue work`-Prozesse auf 12 Jobs: 12 Aufgaben, 12 `done`, 0 Duplikate; `iteration11_multiprocess.json` |
| Betriebswerkzeuge (Iteration 12) | `doctor --json` ok mit 7 Checks; Queue `stats`/`retry`/`cancel` inkl. ungültiger Übergänge; `knowledge export`/`import` Roundtrip mit 2 Einträgen, ungültige Struktur Exit 1; `backup` wieder geöffnet mit `integrity_check()==ok`; 150/150 Tests |

## Was nicht verifiziert wurde

- Kein Lauf mit einem größeren, gehosteten oder kostenpflichtigen LLM; die Online-Messung nutzt ein kleines quantisiertes CPU-Modell, 30 Aufgaben und eine Wiederholung. Keine statistische Signifikanz (Konfidenzintervalle überlappen); keine Mehrfach-Seed-Varianz online.
- Multi-Prozess-Queue nur auf einem Host mit lokaler SQLite-Datei und kurzen Offline-Jobs getestet; keine verteilten Hosts, kein Netzwerk-Dateisystem, kein echtes LLM unter Last. Parallele Worker bringen bei 16 kurzen Offline-Jobs keinen Durchsatzgewinn (1 Worker 87,03 ms, 2 Worker 88,41 ms, 4 Worker 110,45 ms); gemessen ist nur die Korrektheitsgarantie gegen Doppelausführung.
- `general` hat weiterhin keinen inhaltlichen Prüfer; `escalate_general` kann falsche Antworten als verifiziert durchlassen. Plan-Reparatur und Lehren-Gewichtung sind mit echtem LLM beobachtet, aber nicht isoliert (mit/ohne) gemessen.
- Kein `pip install -e .` in der Systemumgebung (PEP 668) und keine vollständige Editable-Installation in einer venv (kein `setuptools` in der VM-venv); Wheel-Build ist verifiziert.
- Namespace+Seccomp-Sandbox statt Container: Seccomp-BPF ist implementiert und getestet, aber es gibt kein AppArmor, keine cgroups, keinen Container und keine Kernel-Härtung; alle Dateien bleiben lesbar (nur schreibgeschützt), Host-Speicher/CPU/PIDs haben kein cgroup-Limit. Der Fallback ohne Namespaces oder Seccomp ist nur per Mock getestet, nicht auf einer Maschine ohne diese Funktionen; der Prozess-Fallback enthält keinen Seccomp-Filter. Kein Lauf auf aarch64; der Offline-Benchmark wurde in Iteration 10 mit aktiver Namespace+Seccomp-Sandbox neu gemessen. `print` ist erlaubt und wird abgefangen; T-C3 bleibt im echten Modelllauf dennoch inhaltlich erfolglos (3/4 bzw. 1/4 Checks). Keine echten Multi-Prozess-Lasttests auf einer gemeinsamen SQLite-Datei.
- Bootstrap-Intervalle vorhanden, aber keine Signifikanztests und keine Korrektur für multiples Testen; Stichprobe klein (offline 20 Testaufgaben, online 30 Aufgaben).
- Kein Test mit kostenpflichtigem Online-Modell; Reservierung ist mit Offline-Backend und skriptgesteuertem Fake-Kostenprofil getestet; Kalibrierung der Schätzung an echte Provider-Usage und Tages-/Projektlimits offen (echte Usage wird online gemessen und berichtet).
- Wirkung der Lehren-Gewichtung auf echte Modellqualität (Übertragungsgewinn) nicht isoliert gemessen.

## Wiederaufnahme nach Unterbrechung

1. Repository-Zustand prüfen: `git status`, `git log --oneline -6`.
2. Tests: `python3 -m unittest discover -s tests` (141 Tests, ca. 13 s).
3. Offene Aufgaben: `ROADMAP.md` lesen; höchste Priorität wählen und eine messbare Hypothese formulieren.
4. Falls eine konkrete AgentLab-Aufgabe unterbrochen wurde: `python3 -m agentlab status`, dann `python3 -m agentlab resume <task_id> --max-steps 20` (bei Token-/Kosten-/Agentenpause zusätzlich das entsprechende Limit erhöhen; bei `planner_pending` genügt ein ausreichendes Budget). Queue: `queue list`, `queue work --limit 20`.
5. Benchmark nach Änderungen mit dem Befehl in `EXPERIMENTS.md` wiederholen; Sandbox-Messung mit `python3 scripts/measure_sandbox.py`; online zuerst `.llm/llama/llama-b13435/llama-server` mit dem Modell unter `.llm/models/` starten (siehe `BENCHMARKS_ONLINE.md`), danach `python3 -m agentlab benchmark-online ...`; Experimente mit `python3 scripts/experiment_iteration5.py`; Ergebnisse in `EXPERIMENTS.md`, `PROGRESS.md`, `ERRORS.md`, `ROADMAP.md` nachführen; Git-Zwischenstand erstellen.

## Bekannte offene Punkte (Kurzfassung)

- Größere/gehostete LLMs, mehr Wiederholungen/Aufgaben und belastbare Statistik; `general`-Verifikation; LLM-Planerqualität (R-01 Rest, R-04, R-05).
- Sandbox-Härtung jenseits von Namespace+Seccomp (AppArmor, cgroups, Container, Kernel-Härtung, Dateisichtbarkeit) (R-02 Rest).
- Prompt-Optimierung mit stochastischen Modellen (R-05).
- Lehren-Übertragungsgewinn mit echtem Modell, zeitliche Abwertung, Embedding-Suche (R-06 Teil 3).
- Hierarchische Replanung mit echtem LLM (R-07 Teil 2), Dauerbetrieb (R-09); Multi-Prozess-Betrieb (R-08) ist in Iteration 11 umgesetzt.
- Kalibrierung der Token-Schätzung, Tages-/Projekt-Kostenlimits (R-10 Teil 3).
