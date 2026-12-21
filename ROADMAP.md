# ROADMAP

Priorisierung nach erwartetem Nutzen und Risiko. Jede Änderung braucht eine vorab festgelegte Metrik, Tests und einen Eintrag in `EXPERIMENTS.md`/`PROGRESS.md`.

## Erledigt (Version 0.1.0, Iterationen 0–11)

- [x] Recherche und Schwachstellenanalyse existierender Multi-Agenten-Systeme (`KNOWLEDGE.md`)
- [x] Deterministischer Planner, optionaler LLM-Planner mit Schema-/DAG-Validierung
- [x] Dynamische AgentFactory, paralleler DAG, Best-of-k-Kandidaten, Mehrheitsvotum
- [x] Unabhängige Verifier für Rechnen, Text, Datensatz, Logik, Code-Sandbox, Integration
- [x] SQLite-Gedächtnis: Tasks, Subtasks, Attempts, Events, Fehlermuster, Reflexionen, Wissen, Statistiken, Experimente, Jobs
- [x] Retry mit Verifier-Feedback, Fehlersignaturen, deduplizierte Lehren in Folge-Prompts (Iteration 3)
- [x] Budget-Guard für Tokens, Kosten, Zeit, Agenten, Schritte; Pause/Resume, Crash-Recovery, dauerhafte Queue
- [x] Reservierung von Tokens und Worst-Case-Kosten vor jedem Worker-Aufruf; keine Budgetüberschreitung in parallelen Tests (Iteration 4, R-10 Teil 1)
- [x] Modell-Router mit Budgetfilter, Kostenschranke, beobachteter Qualität und Fallback; OpenAI-kompatibler Adapter
- [x] UCB1-Prompt-Optimierung, feste Basisvariante
- [x] Isolierte Policy-Evolution mit gepaartem Annahme-Gate (3 Wiederholungen, abwechselnde Baseline/Kandidat-Blöcke, Gate auf mittlerer Latenz); Endpolicy in 5/5 Läufen stabil (Iteration 3, R-03)
- [x] 28-Aufgaben-Korpus, Einzelagenten-Baseline, 240-Record-Benchmark, Skalierbarkeitstest
- [x] Prompt-Scoping (Iteration 2): −23 % Tokens bei Multi-Part, −73 % bei 32 Teilen
- [x] Deterministische Plan-Reparatur mit hartem Deckel (`max_replans`): `reclassify` (falsch etikettierte oder eingabenlose Teilschritte), `split` (nummerierte Teile), `escalate_general`; simuliertes Experiment 0 % → 100 % Erfolg auf 16 Aufgaben (Iteration 5, R-07)
- [x] Lehren-Nützlichkeit: Bewertung injizierter Lehren nach erfolgreichen Folgeversuchen, Rangfolge nach Laplace-Nutzen, Pensionierung bei ≥ 3 Injektionen und < 20 % Erfolg (Iteration 5, R-06 Teil 2)
- [x] Budgetreservierung auch für den optionalen LLM-Planer; Pause vor dem Aufruf mit `planner_pending` und erneute Planung beim Resume (Iteration 5, R-10 Teil 2)
- [x] 95-%-Bootstrap-Konfidenzintervalle über Aufgaben im Benchmark und in `BENCHMARKS.md` (Iteration 5, R-04 Teil 1)
- [x] Evaluation mit echtem lokalen LLM über den OpenAI-kompatiblen Adapter (Iteration 6, R-01): llama.cpp b13435 + Qwen2.5-1.5B-Instruct Q4_K_M, 20 Korpus-Testaufgaben + 10 neue Freitextaufgaben mit deterministischen Rubrics, echte Usage-Tokens, Latenz und Kosten; Bericht `BENCHMARKS_ONLINE.md`, Rohdaten `benchmarks/results/benchmark_online.json`
- [x] Gehärtete Code-Sandbox (Iteration 7, R-02): optionale Namespace-Isolation über `unshare` (User-, Mount-, Netz- und PID-Namespace; Root read-only, `/tmp` als 8-MiB-tmpfs, kein Netz), Steuerung `AGENTLAB_SANDBOX_ISOLATION=auto|strict|off`, automatischer Fallback auf die Prozess-Sandbox; Escape-Tests, Messung in `benchmarks/results/sandbox_overhead.json`
- [x] `print`-Regel geklärt (Iteration 8, E-23): Harmlose `print`-Aufrufe sind erlaubt; die Harness fängt die Ausgabe in einem Puffer von höchstens 4096 Zeichen ab, lehnt `file=` ab und schützt die Ergebnis-Marker. T-C3 mit Demo-`print` besteht 4/4; der erneute echte Modelllauf scheitert weiterhin an Modell-Logikfehlern (3/4 bzw. 1/4 Checks), nicht an der Sandbox (`benchmarks/results/t_c3_recheck.json`)
- [x] Seccomp-BPF in der Namespace-Sandbox (Iteration 9, Review und Offline-Benchmark in Iteration 10, R-02): Die Harness installiert vor dem eigenen Code per `prctl` einen Filter (x86_64: 269 Befehle, 127 gesperrte Syscall-Namen + Schreibflag-Prüfung für `open`/`openat`, `EPERM`; aarch64: 225 Befehle, 108 + `openat`, ungetestet). Blockiert werden u. a. Sockets, Prozessstart/`exec`, `ptrace`, Namespaces/Mount, Kernel-Funktionen, Dateiänderungen inkl. xattr/`fchmodat2`/Legacy-`utime`, Signale, IPC und `openat2`; Lesen bleibt erlaubt. `sandbox_isolation()` verlangt Namespace und Seccomp; `auto` fällt sonst auf die Prozess-Sandbox zurück, `strict` verweigert. Nachweis: Escape-Tests (`Seccomp: 2`, `EPERM` inkl. `setxattr`/`fchmodat2`/`utime`), Fallback-Test ohne Seccomp, Median-Overhead Iteration 10 67,40 → 74,74 ms (+7,34 ms, Faktor 1,109), Kompatibilität 1/1, Offline-Benchmark mit aktiver Sandbox (240 Records; feste Policy 301,90 Tokens, `agentlab_v0` 393,52, Latenz `agentlab` 18,31 / 3,65 ms) (`benchmarks/results/sandbox_overhead.json`, `benchmarks/results/benchmark.json`; archiviert `sandbox_overhead_iteration9.json`, `sandbox_overhead_iteration7.json`)
- [x] 141 automatisierte Tests (Unit, Integration, Sicherheit inkl. `print`-Abfang, Seccomp und Namespace-Sandbox, Last, CLI, Evolution, Budgetreservierung, Replanung, Planerbudget, Lehrengewichtung, Rubric-Grading, Online-Adapter/Online-Modus)
- [x] Multi-Prozess-Queue mit Leases und Idempotenz (Iteration 11, R-08): `claim_next_job`/`heartbeat_job`/`recover_expired_jobs` per `BEGIN IMMEDIATE`, Fencing veralteter Schreiber über `lease_owner`, atomare Deduplizierung aktiver Jobs, deterministische Task-ID `job_<id>` für idempotentes Replay; 6 neue Tests (4 Prozesse/40 Jobs, SIGKILL-Recovery, Replay, 2 Worker/12 Jobs); 147/147 Tests; Messung `benchmarks/results/iteration11_multiprocess.json` (0 Doppelausführungen; bei kurzen Offline-Jobs kein Durchsatzgewinn durch mehr Worker), Offline-Benchmark unverändert (301,9 Tokens/Aufgabe)
- [x] Projektgedächtnis, Bericht, Quellcode-Anlage, Git-Zwischenstände

## Iteration 12 — 100-Ideen-Backlog und Batch 1 (erledigt)

- [x] [IDEAS_100.md](IDEAS_100.md) mit 100 konkreten Ausbauideen und Metriken angelegt.
- [x] Batch 1 umgesetzt: `doctor`, `backup`, `queue stats|retry|cancel`, `queue list` mit `attempts`, `knowledge export|import` (I-01, I-02, I-21 bis I-24, I-56, I-57); 150/150 Tests.
- [x] Batch 2 (Iteration 13): `version`/`--version` (I-03), Lease-Jitter (I-25), `queue list --status/--kind` (I-31), Schema-Version + Alt-DB-Migration (I-34), Korpus-Ground-Truth-Test 28/28 (I-91), Latenz-Perzentile p50/p90/p95 im Bericht (I-94); 154/154 Tests.
- [x] Batch 3 (Iteration 14): `benchmark --compare` (I-90), Freitext-Erweiterung auf 20 Aufgaben (I-97), `queue purge` mit Dry-Run (I-06), kooperativer Abbruch laufender Jobs (I-26), Lückenmarkierung `partN=UNVERIFIED` (I-81); 160/160 Tests.
- [x] Batch 4 (Iteration 15): Einheiten-/Datums-/Prozent-Verifier (I-36/37/38), Tageskostenlimit (I-73), Token-Kalibrierung + ehrliche Datenlücke (I-75), Korpus auf 100 Aufgaben (I-86), Multi-Seed-Benchmark (I-87), Lehren-Abwertung + Transfertest (I-58/59); 173 eigene Tests.
- [x] Batch 5 (Iteration 16): neue Liste `IDEAS_100_NEXT.md` + Batch 1 (N-01 bis N-08): Aufgaben-/Trace-/Wissensfilter, `usage`, Queue-Sortierung, `queue add --goal-file`; 175/175 Projekttests.
- [x] Batch 6 (Iteration 17): N-09 und N-11 bis N-17: Rollenfilter, Idle-Sleep, Fehler-/Label-Filter, Batch-Retry/-Cancel, Tages- und Label-Statistik, Lease-Verlauf; Schema-Version 2; 178/178 Projekttests.
- [x] Batch 7 (Iteration 18): N-10, N-18 bis N-20, N-30: globales `--yes`, `queue purge --json`, `db vacuum`, `db export|import` mit Roundtrip, kompaktes Retry-Feedback; 180/180 Projekttests.
- [x] Batch 8 (Iteration 19): N-21 bis N-23, N-29: Statistik-Verifier (Varianz/Stddev/Perzentile), CSV-Tabellen-Verifier, Regex-Verifier mit ReDoS-Schutz und Timeout, `verify`-CLI für Einzelchecks; 186/186 Projekttests.
- [x] Batch 9 (Iteration 20): N-24 bis N-28: Einheiten-Präfixe `µs/ms/MB/GB` und Zeitumrechnung, Zeitzonen-Offsetdifferenz (ISO Sommer/Winter), Zinseszins, SHA-256/CRC32-Hash-Verifier, Sortier-/Median-Verifier mit Duplikaten und negativen Werten; 193/193 Projekttests. Block C (N-21 bis N-30) vollständig.
- [x] Batch 10 (Iteration 21): N-31, N-32, N-33, N-36: `memory lessons --sort decayed|raw`, `memory export|import <json>` mit Formatvalidierung und idempotentem Doppel-Import, hartes 500-Zeichen-Budget für injizierte Lehren im Prompt; `SECRET_PATTERNS` in `slop_guard.py` in `HARDCODED_LITERAL_PATTERNS` umbenannt; 197/197 Projekttests.
- [x] Batch 11 (Iteration 22): N-34, N-35, N-37 bis N-40: Wissens-Tags inkl. Export/Import, Konfliktliste bei abweichendem Inhalt, lexikalische Lehrensuche mit Bonus im Store und Worker, Episoden hart auf 300 Zeichen, Reparaturstrategie-Statistik und Wissens-Löschung mit Audit-Event; 201/201 Projekttests. Block D (N-31 bis N-40) vollständig.
- [x] Batch 12 (Iteration 23): N-41, N-42, N-48, N-49: `usage --cost-per-day` als ASCII-Tabelle, einmalige `budget_warning` ab 80 % ohne Abbruch, Timeout-Fehler mit Limit und vergangener Zeit, deterministisches Retry-Backoff mit injizierbarer Uhr; 208/208 Projekttests.
- [x] Batch 13 (Iteration 24): N-43, N-44, N-45, N-46, N-47, N-50: Modell-Fallback-Kette auch bei nicht-wiederholbaren Fehlern, `models check`-Healthcheck mit Latenz, Env-Preisprofile (`AGENTLAB_PRICE_PROFILES`/`AGENTLAB_PRICE_PROFILE`) für die Kostenschranke, `estimator_version` und Zeichenlängen in `attempts` (Schema-Version 4) plus Online-Records für `calibrate_tokens.py` (`status: ok`), Bootstrap-CI je Modell/Rolle in `memory models`; 212/212 Projekttests. Block E (N-41 bis N-50) vollständig.
- [ ] Nächste Batches nach `IDEAS_100_NEXT.md` (N-51 bis N-100) und `IDEAS_100.md`: zuerst Block F (Evaluation/Statistik), danach Block G bis J und I-39/I-40/I-41, I-60/I-62/I-67.

## P0 — Als Nächstes (hoher Nutzen, klare Metrik)

### R-01: Evaluation mit echten LLMs — Teil 1 erledigt in Iteration 6
- **Erledigt:** End-to-End-Lauf mit `Qwen2.5-1.5B-Instruct` (Q4_K_M, SHA-256 `6a1a2eb6…9407e`) über `llama-server` b13435, CPU, 2 Threads, Kontext 2048, 1 Slot, Temperatur 0.0, Seed `20261218`. 30 Aufgaben = 20 gehaltene Korpus-Testaufgaben + 10 neue Freitextaufgaben (deterministische Rubrics).
- **Ergebnis:** `single` 36,7 % Erfolg / Qualität 0,378 / 284,2 echte Tokens pro Aufgabe / 2,57 s; `agentlab` 43,3 % / 0,517 / 1.387,2 Tokens / 17,22 s, 5,20 Modellaufrufe, 13,3 % Fehlerquote, 0 USD (lokal). Auf Freitext war AgentLab schlechter (70 % vs. 80 %); die 95-%-Konfidenzintervalle überlappen. Details: `BENCHMARKS_ONLINE.md`, Rohdaten `benchmarks/results/benchmark_online.json`.
- **Gefundene Lücken:** `general`-Verifikation prüft nur nicht-leer (Eskalation kann falsche Antworten als verifiziert markieren); 28-mal `escalate_general`; `print` in Modellcode blockierte T-C3 (in Iteration 8 abgefangen erlaubt); LLM-Planer zerlegt einfache Freitextaufgaben teils falsch/zu fein; Format-Hinweise im Adapter nötig.
- **Offen:** gehostete/größere Modelle, ≥ 3 Wiederholungen und mehr Aufgaben für belastbare Statistik, deterministischer Prüfer für `general`, Prompt-Optimierung mit stochastischen Modellen (R-05).

### R-02: Gehärtete Code-Sandbox — Teil 1 erledigt in Iteration 7, `print`-Regel in Iteration 8, Seccomp in Iteration 9, Review in Iteration 10
- **Ziel:** Ausführung von Modellcode in einem Container/Namespace mit read-only Root, ohne Netzwerk, mit Ressourcenlimits und Seccomp/AppArmor.
- **Erledigt (Iteration 7):** Unprivilegierte Namespaces funktionieren auf der VM (`unshare --user --mount --net --pid --fork --map-root-user`). `run_code_tests` startet die Harness standardmäßig darin: Root im Mount-Namespace read-only remountet (`EROFS`), `/tmp` als 8-MiB-tmpfs, leere Netz-Namespace (`ENETUNREACH`), eigener PID-Namespace (Harness = PID 1), gemappte UID 0, Harness per stdin; Timeout beendet die gesamte Prozessgruppe. Steuerung: `AGENTLAB_SANDBOX_ISOLATION=auto` (Standard, Fallback auf Prozess-Sandbox), `strict` (verweigert Ausführung ohne Namespaces), `off` (nur Prozess-Sandbox).
- **Nachweis:** Escape-Tests in `tests/test_security.py::SandboxIsolationTests` (read-only Root, kein Netz, tmpfs `/tmp`, UID/PID, Timeout, Fallback, Strict-Modus). Messung (archiviert als `benchmarks/results/sandbox_overhead_iteration7.json`, Skript `scripts/measure_sandbox.py`): Median 75,36 ms (Prozess) vs. 95,36 ms (Namespace) je Code-Prüfung, +20,00 ms (+26,5 %); Mittel 75,39 vs. 96,24 ms. Offline-Benchmark `benchmark.json` (Iteration 7): `single`, `agentlab` und `agentlab_serial` bei Erfolg, Qualität und Tokens unverändert (95,25 / 301,90 / 301,90); `agentlab_v0` weiterhin 392,35 Tokens (Kategorieverteilung schwankte leicht durch UCB); Code-Kategorie `agentlab` 100 % / 322,8 Tokens. Latenz `agentlab` 24,91 ms Mittel / 7,36 ms Median (Iteration 5: 21,07 / 4,68; Sandbox-Overhead plus VM-Schwankung).
- **Erledigt (Iteration 8, E-23):** `print` aus der Sperrliste entfernt; die Harness ersetzt es durch `_safe_print` mit einem Puffer von höchstens 4096 Zeichen, ohne stdout/stderr und ohne Dateischreibzugriff; `file=` ungleich `None` wird abgelehnt. Tests: gefälschte Marker werden abgefangen, 50.000 Zeichen Ausgabe bleiben begrenzt, T-C3 mit Demo-`print` besteht 4/4. Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`): `single` 3/4 Checks, `agentlab` 1/4 Checks, beide ohne Sandbox-Fehler; die restlichen Fehler sind Modelllogik.
- **Erledigt (Iteration 9, Seccomp-BPF):** Die Harness installiert vor dem eigenen Code per `prctl` einen Seccomp-BPF-Filter (x86_64: 249 Befehle, 117 gesperrte Syscall-Namen + Schreibflag-Prüfung für `open`/`openat`; `EPERM`; aarch64-Tabelle vorhanden, ungetestet). Blockiert werden u. a. Sockets, `clone`/`fork`/`exec`, `ptrace`, Namespaces/Mount, Kernel-Funktionen, Dateiänderungen, Signale, IPC und `openat2`; schreibendes `open`/`openat` wird abgelehnt, Lesen bleibt erlaubt. `sandbox_isolation()` verlangt Namespace **und** Seccomp; `auto` fällt sonst auf die Prozess-Sandbox zurück, `strict` verweigert. Nachweis: Escape-Tests (Seccomp-Modus 2, `Seccomp_filters: 1`, `EPERM` für Socket/Fork/Exec/Schreiben, Lesen erlaubt), Fallback-Test ohne Seccomp; Messung: Median 62,60 ms (Prozess) vs. 75,76 ms (Namespace+Seccomp), +13,16 ms (Faktor 1,210), Strict 72,66 ms, Kompatibilität 1/1 in allen Modi; 141/141 Tests. Alte Iteration-7-Messung archiviert (`sandbox_overhead_iteration7.json`). AppArmor/cgroups/Container nicht nutzbar (AppArmor-Parser fehlt, Profil `unconfined`; delegiertes cgroup-Verzeichnis nicht schreibbar, cgroup2-Mount im User-Namespace verweigert; keine Container-Werkzeuge); Offline-Benchmark in Iteration 9 nicht neu gemessen.
- **Erledigt (Iteration 10, Review):** Filterlücke bei Datei-Metadaten geschlossen (E-24): `setxattr`-Familie, `fchmodat2` und x86_64 `utime`/`utimes`/`futimesat` fehlten und lieferten nur `EROFS` (30) statt `EPERM` (1); jetzt 127 gesperrte Namen / 269 Befehle (x86_64), 108 + `openat` / 225 (aarch64, ungetestet). Tests erweitert (`O_RDONLY|O_TRUNC`, `openat` `O_RDWR`, `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2`, `utime` → `EPERM`); Syscall-Nummern gegen Header abgeglichen; Messskript und Doku-Widersprüche korrigiert; 141/141 Tests. Sandbox-Messung Iteration 10: Median 67,40 ms (Prozess) vs. 74,74 ms (Namespace+Seccomp), +7,34 ms (Faktor 1,109), `strict` 75,03 ms, Kompatibilität 1/1 (`benchmarks/results/sandbox_overhead.json`; Iteration 9 archiviert als `sandbox_overhead_iteration9.json`). Offline-Benchmark mit aktiver Seccomp-Sandbox (`benchmarks/results/benchmark.json`, `BENCHMARKS.md`, 240 Records): Erfolg, Qualität und Tokens der festen Policy unverändert (95,25 / 301,90 / 301,90), `agentlab_v0` 393,52 (UCB-Schwankung), Latenz `agentlab` 18,31 / 3,65 ms, Code 79,83 ms (VM-abhängig).
- **Offen:** AppArmor-Profil, cgroups-Limits und Container-Isolation fehlen weiterhin; keine Härtung gegen Kernel-Lücken in Seccomp/User-Namespaces; alle Dateien bleiben lesbar; kein Lauf auf aarch64.

### R-04: Größerer, leakage-geprüfter Korpus und Statistik (Teil 1 erledigt)
- Erledigt: 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples) in `summarize_records`, `BENCHMARKS.md` und Tests; zeigt die Breite der Tokens (±20 %) und die gesättigte Erfolgsquote. Iteration 25 ergänzt getrennte Kategorie-CIs mit sichtbarer Überlappung, `benchmark --only`, Task-/Gesamt-Zeitlimits, JSONL-Teilberichte und den Freitext-Leakage-Check. Iteration 26 ergänzt Permutationstests mit Bonferroni-Hinweis, Multi-Seed mit Wiederholungs-Laufzählung, Online-Kostenabweichung in Prozent, Reproduzierbarkeitsmanifest (`scripts/reproduce_check.py`) und das validierte Experiment-Archiv (`agentlab/experiments.py`).
- Offen: Mindestens 100 Aufgaben, davon ein signifikanter Anteil unbeobachteter Testfälle; Varianz über ≥ 5 Seeds; externe Aufgaben nur mit sauberer Lizenz und reproduzierbarer Umgebung.
- **Metriken:** Konfidenzintervalle, Varianz über ≥ 5 Seeds; Fehleranalyse nach Kategorien.
- **Akzeptanz:** vorab festgelegter Auswertungsplan; keine nachträgliche Testauswahl.

## P1 — Wichtige Verbesserungen

### R-05: Prompt-Optimierung mit stochastischen Modellen
- Größere Variantenbibliothek (z. B. rollenspezifische Few-Shot-Beispiele, Formatvorlagen), UCB vs. Thompson-Sampling vs. feste Baseline auf echtem LLM vergleichen.
- **Metrik:** Qualitätsgewinn auf gehaltenem Test-Split bei gleichem Tokenbudget; Overfitting-Kontrolle durch frischen Test-Split.
- **Akzeptanz:** messbarer Vorteil oder dokumentierte Nullhypothese; UCB wird nicht als „besser“ bezeichnet, wenn nur Promptlänge gemessen wurde.

### R-06: Gedächtnis weiter verdichten und Relevanz bewerten (Teile 1 und 2 erledigt)
- Erledigt Teil 1: `lessons_for` dedupliziert pro Fehlersignatur, bevorzugt die neueste aufgelöste Lehre und dupliziert kein Fehlermuster; Tests in `tests/test_store.py`.
- Erledigt Teil 2 (Iteration 5): `lesson_stats` zählt Injektionen und erfolgreiche Folgeversuche je Lehre; Rangfolge nach Laplace-Nutzen `(Erfolge+1)/(Injektionen+2)`, dann Aktualität; Pensionierung bei ≥ 3 Injektionen und < 20 % Erfolg (auch im Fehlermuster-Zweig); Experiment: schädliche Lehre pensioniert, Lehren-Tokens 68 → 35.
- Offen: Zeitliche Abwertung nach Alter, Übertragungsgewinn auf neuen Fehlerklassen mit echtem LLM messen, optional Embedding-Suche als optionale Abhängigkeit.
- **Metrik:** Übertragungsgewinn auf neuen Fehlerklassen; Prompt-Token-Overhead; Anzahl falsch injizierter Lehren.
- **Akzeptanz:** kontrolliertes Experiment mit/ohne Lehren; keine Verschlechterung der Erfolgsquote.

### R-07: Hierarchische Planung und Replanung (Teil 1 erledigt)
- Erledigt (Iteration 5): deterministische Reparatur fehlgeschlagener Teilschritte in fester Reihenfolge `reclassify` → `split` → `escalate_general`, jede Strategie höchstens einmal pro Teilschritt, harter Deckel `max_replans` (0..8, Standard 2), Ereignis `plan_repaired`, Plan-Synchronisierung in SQLite; Tests in `tests/test_replan.py`.
- Nachweis: simuliertes Planerversagen auf 16 Testaufgaben: 0 % → 100 % Erfolg, 16 Reparaturen, mittlere Tokens 70,0 → 449,7 (ein zusätzlicher fehlgeschlagener General-Aufruf je Aufgabe).
- Beobachtung mit echtem LLM (Iteration 6): 28 Reparaturen, ausschließlich `escalate_general`; `reclassify` und `split` wurden nicht ausgelöst. Eskalation rettete einzelne Aufgaben (z. B. T-S5, FT-2), markierte aber wegen des Nicht-Leer-Verifiers auch inhaltlich falsche Antworten als verifiziert.
- Offen: hierarchische Replanung mit echtem LLM (Teilresultate bewerten, Hilfsberechnungen einfügen), Replanung über mehrere Teilschritte hinweg, Lernen erfolgreicher Reparaturmuster, Prüfer für allgemeine Antworten.
- **Metrik:** Erfolgsquote bei Aufgaben, die initial fehlschlagen; Zusatzkosten; Endlosschleifen-Schutz.
- **Akzeptanz:** Replanung nur bei nachweisbarem Nutzen; DAG- und Budget-Invarianten bleiben getestet.

### R-08: Multi-Prozess-Betrieb und Idempotenz — erledigt in Iteration 11
- **Umsetzung:** `jobs` mit `lease_owner`, `lease_expires_at`, `attempts`; atomare Übernahme per `BEGIN IMMEDIATE`; Heartbeat im Worker-Prozess; Reclaim abgelaufener Leases; Fencing veralteter Schreiber; idempotente Job-Deduplizierung und deterministische Task-ID `job_<id>` gegen Doppelausführung nach Crash. Optionale PostgreSQL/Redis wurden nicht eingeführt (nicht nötig für den Ein-Host-Betrieb).
- **Nachweis:** `tests/test_store.py`, `tests/test_multiprocess.py` (4 Prozesse/40 Jobs: jeder Job genau einmal; SIGKILL-Worker reklamiert, `attempts=2`; Replay erzeugt 1 statt 2 Aufgaben; 2 Worker/12 Jobs: 0 Duplikate). Messung `benchmarks/results/iteration11_multiprocess.json`: 16 Jobs, 0 doppelte Aufgaben; Durchsatz 1/2/4 Worker 87,03/88,41/110,45 ms (kein Gewinn bei kurzen Offline-Jobs, Start-/SQLite-Overhead dominiert). 147/147 Tests.
- **Offen:** verteilter Betrieb über mehrere Hosts, Uhrenversatz, Netzwerk-Dateisysteme, echte Last mit LLM-Aufrufen; ein Worker, der seine Lease verliert, bricht laufende Arbeit nicht ab (Ergebnis wird verworfen).

### R-09: Dauerbetriebs-Dienst
- `agentlab daemon` mit Queue-Worker, geplanter Policy-Evolution, Berichtsrotation und sauberem Shutdown; Betrieb über Tage mit Checkpoints.
- **Metrik:** 24-h-Soak-Test, Speicherleck, abgeschlossene Jobs, Wiederaufnahme nach Neustart.
- **Akzeptanz:** reproduzierbarer Soak-Test mit Protokoll.

### R-10: Budgetreservierung vervollständigen (Teile 1 und 2 erledigt)
- Erledigt Teil 1: Worker-Aufrufe reservieren Tokens (geschätzter Prompt + maximale Completion) und Worst-Case-Kosten aller erschwinglichen Modelle atomar; Test mit drei parallelen Workern und 1500-Token-Limit pausiert ohne Überschreitung; Kostentest pausiert vor dem ersten Aufruf.
- Erledigt Teil 2 (Iteration 5): Auch der optionale LLM-Planer reserviert vor dem Aufruf; bei zu kleinem Budget wird die Aufgabe vor dem Planeraufruf mit `planner_pending=true` pausiert und beim Resume mit größerem Budget erneut geplant; Tests in `tests/test_replan.py` (Token- und Kostenbudget).
- Offen: Kalibrierung der Token-Schätzung an echten Provider-Usage; Puffer/Ablehnung bei nicht kalibrierten Online-Modellen; Kostenlimits pro Tag/Projekt.
- **Metrik:** Maximale Budgetüberschreitung = 0 auch mit Planer und Online-Provider; Schätzfehler gegenüber echter Usage.
- **Akzeptanz:** Test mit parallelen Aufrufen, Planer und knappem Budget.

### R-11: Isolierte Code-Verbesserung (Patch-Pipeline)
- Vorschläge für Quellcode-Änderungen in isoliertem Worktree/Container erzeugen, Tests und Benchmarks ausführen, Diff und Risikobericht vorlegen; automatische Übernahme nur für unkritische, messbar verbessernde Änderungen mit Freigabe.
- **Metrik:** Anteil korrekter Patches, Regressionen = 0, Nachvollziehbarkeit.
- **Akzeptanz:** strikte Trennung von Vorschlag und Übernahme; niemals ohne Tests/Review in den Hauptzweig.

## P2 — Später

- R-12: Tool-Plugin-System mit Manifest, Berechtigungen und Audit.
- R-13: Human-in-the-Loop-Freigaben für kritische Seiteneffekte.
- R-14: Weitere Aufgabenarten (Tabellenanalyse, Web-Recherche mit Quellen, mehrsprachige Texte) mit unabhängigen Oraken.
- R-15: Optionale Weboberfläche/Trace-Viewer für Ereignisse und Kosten.
- R-16: Verteilter Betrieb über mehrere Maschinen mit zentraler Queue.
- R-17: Kalibrierte Unsicherheit pro Teilschritt (Konfidenz statt nur binärer Verifikation).

## Erledigte P0-Aufgabe aus Iteration 2 (zur Nachvollziehbarkeit)

### R-03: Stabiler Evolutions-Gate — erledigt in Iteration 3
- **Ursprüngliches Ziel:** Entscheidungen nicht auf eine einzelne laute Latenzmessung stützen.
- **Umsetzung:** Kandidat und aktive Baseline laufen abwechselnd in Blöcken innerhalb desselben isolierten Worker-Prozesses; Standard sind 3 Wiederholungen. Gate: keine Qualitätsverschlechterung; bei gleicher Qualität mindestens 2 % weniger Tokens und höchstens 15 % mehr mittlere Wanduhrzeit pro Aufgabe; bei Qualitätsgewinn höchstens 25 % mehr Tokens und 25 % mehr mittlere Latenz.
- **Abweichung von der ursprünglichen Idee:** Der Median erwies sich bei der ms-skalierten Mischlast als instabil (bei `lean-exploration` bis +48,7 % zwischen gepaarten Läufen), die gepaarte mittlere Latenz blieb in zwölf gepaarten Vergleichen (je Kandidat sechs) innerhalb von +2,6 %. Deshalb ist die mittlere Latenz die Gate-Metrik; der Median wird weiterhin berichtet.
- **Nachweis:** `benchmarks/results/evolution_stability.json` (5 Seeds, 3 Wiederholungen): `lean-exploration` 5/5, `lean-fixed-base` 5/5, Endpolicy `fixed_base` 5/5. Vorherige Gate-Versionen zum Vergleich: `evolution_stability_v1_unpaired.json` (3/5 Endpolicy), `evolution_stability_v2_paired_median.json` (5/5 Endpolicy, aber `lean-exploration` nur 3/5).

## Checkpoint-Anweisungen

- **Zustand:** Code und Tests im Repository; finaler Offline-Benchmark in `benchmarks/results/benchmark.json` (Iteration 10, Namespace+Seccomp); Online-Benchmark in `benchmarks/results/benchmark_online.json`; T-C3-Recheck in `benchmarks/results/t_c3_recheck.json`; Sandbox-Messung `benchmarks/results/sandbox_overhead.json` (Iteration 10; archiviert `sandbox_overhead_iteration9.json`, `sandbox_overhead_iteration7.json`); archivierte Iterationen `benchmark_iteration1.json` bis `benchmark_iteration4.json`; Iterations-5-Experimente `iteration5_experiments.json`; Stabilitätsläufe `evolution_stability*.json`; Berichte und Gedächtnis im Wurzelverzeichnis.
- **Standard-Home** (`~/.agentlab`) enthält keine für die Fortsetzung nötigen Projektgegenstände; alle Benchmarks nutzten temporäre Verzeichnisse.
- **Starten:** `python3 -m unittest discover -s tests` (141 Tests) und `python3 -m agentlab --help`.
- **Online-Modell:** Modell und llama.cpp liegen ignoriert unter `.llm/` (nicht im Repository); Start: `.llm/llama/llama-b13435/llama-server -m .llm/models/qwen2.5-1.5b-instruct-q4_k_m.gguf --host 127.0.0.1 --port 11434 -c 2048 -t 2 -np 1 --no-webui` mit `LD_LIBRARY_PATH=.llm/llama/llama-b13435`. Danach `python3 -m agentlab benchmark-online ...` (siehe `BENCHMARKS_ONLINE.md`).
- **Sandbox-Messung:** `python3 scripts/measure_sandbox.py` schreibt `benchmarks/results/sandbox_overhead.json` (Iteration 10: Namespace+Seccomp; archiviert `sandbox_overhead_iteration9.json` und `sandbox_overhead_iteration7.json`); `AGENTLAB_SANDBOX_ISOLATION=strict` erzwingt Namespaces und Seccomp, `off` deaktiviert sie.
- **Nächster Schritt:** R-04 (Korpus ≥ 100 Aufgaben, mehrere Seeds) und größere/gehostete Modelle für Aussagekraft; `general`-Verifikation und Prompt-Optimierung (R-05) auf echten Modellen; danach R-09 (Dauerbetrieb). R-08 ist in Iteration 11 abgeschlossen.
- **Bei Zeitlimit:** Dieses Dokument, `PROGRESS.md`, `EXPERIMENTS.md`, `ERRORS.md` und `git log` reichen zur Wiederaufnahme; keine manuellen Zwischenschritte nötig.
