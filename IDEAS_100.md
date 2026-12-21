# 100 IDEAS — priorisierter Ausbauplan für AgentLab

Jede Idee hat eine Metrik und bleibt innerhalb der Regeln: nur Python-Standardbibliothek,
kostenlos/lokal lauffähig, deterministische Verifikation, keine Behauptung ohne Messung.
Status: `[x]` umgesetzt und getestet, `[ ]` offen. Die Nummer ist die stabile Idee-ID.

## A — Betrieb, CLI und Diagnose (1–20)

- [x] **I-01 `doctor`-Befehl:** prüft Python-Version, Home-Schreibbarkeit, SQLite-`quick_check`, Offline-Backend, Queue-Leases, Policy und Sandbox-Modus; Exit 1 bei Problemen. Metrik: erkennt alle Fehlerklassen, JSON-Ausgabe.
- [x] **I-02 `backup <pfad>`:** konsistenter Online-Backup per `sqlite3.Connection.backup`. Metrik: Backup öffnet sich, `integrity_check()=="ok"`.
- [x] **I-03 `version`-Befehl + `--version`:** gibt `agentlab.__version__` und Python/SQLite-Version aus. Metrik: ein Aufruf, JSON optional.
- [x] **I-04 `doctor --fix`:** repariert fehlende Home-Ordner, alte Job-Spalten und WAL-Dateien ohne Datenverlust. Metrik: idempotenter Lauf.
- [x] **I-05 `queue work --until-done`:** arbeitet, bis die Queue leer ist, mit Zeitlimit und sauberem Signal-Handling. Metrik: kein verwaister Lease nach SIGTERM.
- [x] **I-06 `queue purge --status done --older-than 7`:** löscht alte Jobs nach Status/Zeitfenster; Aufgaben bleiben unberührt. Metrik: Dry-Run zählt ohne Löschen, Tests prüfen nur passende Status.
- [x] **I-07 `run --dry-run`:** zeigt Plan und Kosten-/Token-Schätzung, ohne Modellaufruf. Metrik: 0 Modellaufrufe, Plan valide.
- [x] **I-08 `run --from-file <datei>`:** liest lange Ziele aus Datei oder `-` für stdin. Metrik: identischer Plan wie direkte Eingabe.
- [x] **I-09 `task rename`/`task delete`:** verwaltet Aufgaben-Metadaten getrennt von der Queue. Metrik: referenzielle Integrität der Subtasks.
- [x] **I-10 `init --force` mit Bestätigung:** initialisiert neue Homes sicher und überschreibt nie ohne `--force`. Metrik: bestehende DB bleibt ohne Flag unverändert.
- [x] **I-11 Konfigurationsdatei `agentlab.toml`:** Budgets, Policy und Backend-URLs deklarativ lesbar (nur stdlib `tomllib`). Metrik: CLI-Flags überschreiben Datei; Test mit Beispielkonfiguration.
- [x] **I-12 Umgebungsvariablen-Übersicht `doctor --env`:** zeigt gesetzte `AGENTLAB_*`-Variablen mit maskierten Secrets. Metrik: keine Klartext-Keys in Ausgabe.
- [x] **I-13 Einheitliche Exit-Codes:** 0 Erfolg, 1 Fehler, 2 Pause, 3 Budget, 4 Lease-Verlust. Metrik: dokumentiert und in Tests geprüft.
- [x] **I-14 `--quiet`/`--verbose` global:** steuert Ausgabemenge ohne JSON zu verändern. Metrik: JSON bleibt byte-gleich.
- [x] **I-15 Shell-Completion-Export:** `agentlab completion bash|zsh` erzeugt statische Vervollständigung. Metrik: Parser-Befehle und Optionen vollständig.
- [x] **I-16 `status --follow`:** verfolgt Aufgabenstatus per Polling bis Ende. Metrik: bricht bei Strg+C sauber ab.
- [x] **I-17 `trace --format jsonl`:** eine Zeile pro Ereignis für Log-Pipelines. Metrik: gültiges JSONL, gleiche Ereigniszahl.
- [x] **I-18 `config show`:** zeigt effektive Budgets, Policy und Router-Profile. Metrik: reproduzierbar aus Argumenten + DB.
- [x] **I-19 Fehlermeldungs-Hilfe:** jeder CLI-Fehler nennt den nächsten sinnvollen Befehl. Metrik: Tests prüfen Hinweis bei Pause/Budget/Lease.
- [x] **I-20 Barrierefreie Ausgabe:** ASCII-Fallback bei `NO_COLOR=1` und schmalen Terminals. Metrik: keine Steuerzeichen in `--json`.

## B — Queue, Persistenz, Betriebssicherheit (21–35)

- [x] **I-21 `queue stats [--json]`:** zählt Jobs nach Status/Art, Versuche und abgelaufene Leases. Metrik: exakte Zählung nach Übergängen.
- [x] **I-22 `queue retry <id>`:** reiht `failed`/`paused`/`cancelled`-Jobs wieder ein, lehnt `done`/`running` ab. Metrik: Statusübergänge getestet.
- [x] **I-23 `queue cancel <id>`:** bricht `queued`/`paused`-Jobs mit Fehlergrund ab. Metrik: laufende/done Jobs unverändert.
- [x] **I-24 Jobs zeigen `attempts` in `queue list`:** macht Wiederholungen sichtbar. Metrik: Spalte in Text und JSON.
- [x] **I-25 Lease-Verlängerung mit Jitter:** verhindert Herzschlag-Synchronität vieler Worker. Metrik: Intervall liegt zwischen 0,8 und 1,2 der Basis (`lease/3`), 50 Seeds getestet.
- [x] **I-26 Kooperatives Abbruchsignal:** `cancel` setzt bei laufenden Jobs `cancel_requested`; Engine prüft zwischen Teilschritten und pausiert mit `cancelled by user`; Worker markiert den Job `cancelled`; abgelaufene laufende Jobs mit Flag werden terminal `cancelled` statt neu eingereiht. Metrik: Test mit sofortigem Flag (0 Modellaufrufe) und Resume.
- [x] **I-27 Job-Prioritäten:** `--priority` und stabile FIFO-Reihenfolge je Priorität. Metrik: höhere Priorität startet zuerst.
- [x] **I-28 Sichtbarkeits-Timeout getrennt von Lease:** Heartbeat-Fehler zählt hoch, Warnung nach 3 Fehlern. Metrik: Warnereignis ohne Job-Verlust.
- [x] **I-29 Dead-Letter-Queue:** Jobs nach N Fehlschlägen in `failed` mit Grund und manuellem Retry archivieren. Metrik: kein automatisches Endlos-Replay.
- [x] **I-30 Job-Ereignisse:** `job_events`-Tabelle für Claim, Heartbeat, Reclaim, Abschluss. Metrik: Forensik eines SIGKILL-Falls vollständig.
- [x] **I-31 `queue list --status/--kind`:** Filter für Betrieb und Tests. Metrik: SQL-`WHERE`, Tests prüfen gefilterte IDs.
- [x] **I-32 Aufgaben-Archiv:** alte `completed`-Aufgaben in separate Tabelle/Datei verschieben, Suche bleibt. Metrik: DB-Größe sinkt, Liste konsistent.
- [x] **I-33 DB-Wachstum begrenzen:** Retention für `attempts`, `events`, `knowledge` mit konfigurierbaren Grenzen. Metrik: VACUUM-freundlich, keine laufenden Daten gelöscht.
- [x] **I-34 Schema-Version in `meta`:** Migrationen versioniert; neueres Schema wird abgelehnt, alte DB ohne Lease-Spalten wird migriert. Metrik: `schema_version()==1`, Upgrade-Test bestanden.
- [x] **I-35 Export/Import der Queue:** offene Jobs zwischen Homes übertragen, ohne Duplikate. Metrik: Roundtrip gleiche Job-IDs/Payloads.

## C — Verifikation, Tools, Sandbox (36–55)

- [x] **I-36 Verifier für Einheitenrechnung:** `Convert: <wert> <einheit> to <einheit>` für Länge, Masse, Zeit, Volumen; Dimensionsfehler werden abgelehnt. Metrik: Tests mit falscher Einheit/Dimension scheitern.
- [x] **I-37 Datum-/Zeit-Verifier:** ISO-Differenz, Tagesverschiebung und Wochentag; neue Aufgabenkategorie `datetime` mit Ground Truth. Metrik: 6 Testaufgaben + Planner-/Verifier-Tests.
- [x] **I-38 Prozent-/Zins-Verifier:** Prozent von Wert, Rabatt und einfache Zinsen; neue Aufgabenkategorie `percent`. Metrik: 100 % auf neuen Testaufgaben (Ground-Truth-Test 80/80 Testaufgaben).
- [x] **I-39 Statistik-Verifier:** Varianz, Standardabweichung, Perzentile zusätzlich unterstützen. Metrik: exakte Ausgabe mit Toleranz.
- [x] **I-40 CSV-Tabellen-Verifier:** Zeilen/Spalten, Summen und Filter auf kleine CSV-Texte. Metrik: deterministischer Parser ohne Abhängigkeiten.
- [x] **I-41 Regex-/Such-Verifier:** Muster finden, zählen, ersetzen mit begrenzter Länge. Metrik: ReDoS-Schutz durch Längenlimit.
- [x] **I-42 Sortier-/Suchalgorithmen als Code-Recipes:** `bisect`, Merge, Top-k im Offline-Backend. Metrik: neue Code-Tests 100 %.
- [x] **I-43 Sandbox-Test für `openat2`-Pfadflags:** zusätzliche Escape-Muster und `O_TMPFILE`. Metrik: `EPERM` in Filtertests.
- [x] **I-44 Sandbox-Statistik:** `doctor --sandbox-probe` gibt aktiven Modus und Fehlergrund aus. Metrik: klar unterscheidbar `process`/`namespace`/`strict`.
- [x] **I-45 Output-Schema-Prüfung:** optionales JSON-Schema pro Aufgabenart für strukturierte Antworten. Metrik: falsches Format wird vor Retry erkannt.
- [x] **I-46 Retry-Feedback verdichten:** nur relevante Fehlerzeile + erwartetes Format injizieren. Metrik: weniger Prompt-Tokens bei gleicher Erfolgsquote.
- [x] **I-47 Verifier-Registry:** Verifier über Namen/Dekorator registrieren statt if-Kette. Metrik: ein neuer Kind-Test ohne Änderung an `verify_subtask`.
- [x] **I-48 Property-Tests für Rechenparser:** zufällige gültige Ausdrücke mit unabhängigem Python-Ausdruck vergleichen. Metrik: 1000 Seeds ohne Abweichung. Test: `tests/test_fuzz_robustness.py::test_property_1000_expressions_match_python_reference`.
- [x] **I-49 Fuzz-Test für Planner:** zufällige Freitexte, leere Eingaben, tiefe Nummerierungen. Metrik: keine Ausnahme außer `PlanValidationError`. Tests: `tests/test_fuzz_robustness.py::test_random_goal_text_never_crashes_planner`, `test_random_planner_payloads_only_succeed_or_raise_validation_error`.
- [x] **I-50 Ressourcenprofil pro Verifier:** misst CPU/Peak-RSS je Aufgabentyp. Metrik: Bericht in Benchmark-JSON. Test: `tests/test_benchmarks.py::test_benchmark_json_schema_accepts_run_and_rejects_missing_keys`.
- [x] **I-51 Timeout-Fehler unterscheidbar:** `TimeoutError` mit verbrauchter Zeit statt allgemeinem Fehlertext. Metrik: Retry-Entscheidung klar.
- [x] **I-52 Sandbox-Ausgabe maskieren:** Modellcode soll keine Host-Pfade in Fehlermeldungen leaken. Metrik: Regex-Test auf Pfadmaskierung.
- [x] **I-53 AST-Allowlist härten:** `match`, Comprehensions, Walrus gezielt prüfen/erlauben. Metrik: sichere Beispiele bestehen, Exploits scheitern.
- [x] **I-54 Deterministische Zufallsquelle im Sandbox-Code:** seeded `random` erlauben ohne globale Wirkung. Metrik: reproduzierbare Code-Checks.
- [x] **I-55 Verifier-Diagnose `agentlab verify "<beispiel>"`:** führt einen Einzelcheck interaktiv aus. Metrik: ein Befehl, Exit-Code wie Test.

## D — Gedächtnis und Lernen (56–70)

- [x] **I-56 `knowledge export <pfad>`:** exportiert alle Wissenseinträge als versioniertes JSON. Metrik: Roundtrip identisch.
- [x] **I-57 `knowledge import <pfad>`:** importiert mit Validierung und Upsert; ungültige Dateien scheitern mit Exit 1. Metrik: keine stillen Teilimporte bei Formatfehlern.
- [x] **I-58 Zeitliche Abwertung von Lehren:** Nutzen wird mit Halbwertszeit (Standard 7 Tage) abgewertet. Metrik: Test und Experiment: alte perfekte Lehre verliert gegen frische moderate Lehre.
- [x] **I-59 Lehren-Transfertest:** kontrolliertes Experiment mit simuliertem Modell (kein echtes LLM): 0 % → 100 % Erfolg, 229 → 129 Tokens (−43,67 %). Metrik: JSON `iteration15_lessons_transfer.json`.
- [x] **I-60 Lexikalische Lehrensuche:** Suchbegriffe aus aktuellem Fehler statt nur `kind`. Metrik: relevantere Lehre in Top-3.
- [x] **I-61 Embedding-Suche optional:** lokale, kostenlose Erweiterung hinter Adapter, Offline-Fallback. Metrik: kein Pflichtimport, deterministischer Fallback. Test: `tests/test_embeddings.py::test_local_embedding_is_deterministic_and_normalized`.
- [x] **I-62 Wissens-Konflikterkennung:** gleiche Keys mit abweichendem Inhalt markieren und Version behalten. Metrik: Konfliktliste in `memory`-Ausgabe.
- [x] **I-63 Episoden komprimieren:** kurze, deduplizierte Episodenzusammenfassungen statt Volltext. Metrik: Token-Ersparnis bei Knowledge-Abruf.
- [x] **I-64 Erfolgreiche Reparaturmuster lernen:** `reclassify`/`split`/`escalate`-Erfolge je Fehlersignatur zählen. Metrik: Reparaturwahl nutzt Historie. Test: `tests/test_replan.py::test_reclassify_repairs_mislabeled_general_subtask`.
- [x] **I-65 Modell-Statistiken mit Bootstrap-CI:** Konfidenzintervalle pro Modell/Rolle. Metrik: Bericht zeigt Unsicherheit. Test: `tests/test_store.py::test_prompt_and_model_stats`.
- [x] **I-66 Prompt-Statistiken exportieren:** `memory prompts --json` inkl. UCB-Werte und Rang. Metrik: nachvollziehbare Auswahl.
- [x] **I-67 Lehren-Prompt-Budget:** hartes Zeichen-/Tokenlimit für injizierte Lehren. Metrik: keine Prompt-Überschreitung.
- [x] **I-68 Fehlermuster zusammenführen:** ähnliche Signaturen über Normalisierung hinaus clustern. Metrik: doppelte Muster sinken kontrolliert. Test: `tests/test_store.py::test_cluster_error_patterns_groups_similar_signatures`.
- [x] **I-69 Wissens-Tags:** optionale Tags für Filter und Suche. Metrik: `knowledge list --tag`.
- [x] **I-70 Löschfunktion mit Audit:** `knowledge delete`/`memory forget` mit Grundprotokoll. Metrik: Löschung im Eventlog nachvollziehbar.

## E — Planner, Engine, Budgets (71–85)

- [x] **I-71 LLM-Plan-Reparatur bei Schemafehlern:** ungültiges JSON gezielt mit Fehlermeldung erneut anfragen. Metrik: Planfehlerrate im Fake-Model sinkt. Test: `tests/test_engine.py::PlanRepairTests.test_planner_retries_invalid_json_and_succeeds`.
- [x] **I-72 Plan-Kostenansicht:** geschätzte Tokens/Kosten pro Teilschritt vor Ausführung (`--dry-run`). Metrik: Abweichung zu realer Nutzung gemessen. Test: `tests/test_engine.py::test_dry_run_includes_per_subtask_estimates`.
- [x] **I-73 Tageskostenlimit:** `max_daily_cost_usd`/`--max-daily-cost-usd`, Summe aus `attempts` je UTC-Tag, Reservierung verhindert Überschreitung. Metrik: Pause vor Modellaufruf + Reservierungstest.
- [x] **I-74 Projektspezifische Limits:** Budgets per `--budget-profile` oder Meta-Schlüssel. Metrik: Profile isolieren Homes. Test: `tests/test_product_workflows.py::test_profiles_isolate_budget_and_policy_values`.
- [x] **I-75 Token-Schätzung kalibrieren:** `calibration.py` + `scripts/calibrate_tokens.py`; Test zeigt sinkenden mittleren Fehler. Ehrliche Grenze: historischer `benchmark_online.json` hat keine Zeichenlängen, daher `insufficient_data` und Faktor 4 bleibt.
- [x] **I-76 Weiche Budgetwarnung:** Warnereignis bei 80 % Verbrauch ohne Abbruch. Metrik: Event in Trace. Test: `tests/test_engine.py::test_budget_warning_event_once_per_task`.
- [x] **I-77 Schrittweise Parallelitätsanpassung:** Breite dynamisch nach Backoff/Latenz. Metrik: weniger Latenz bei gleichen Tokens (kontrolliert). Test: `tests/test_engine.py::test_dynamic_parallelism_controlled_comparison_shrinks_on_latency_and_recovers`.
- [x] **I-78 Checkpoint-Versionierung:** Plan-/Config-Hash je Resume-Event. Metrik: Manipulationserkennung bei kaputtem State. Test: `tests/test_engine.py::test_resume_rejects_modified_plan_hash`.
- [x] **I-79 Abbruch bei nicht-wiederholbarem Verifierfehler:** sofort `failed` ohne unnötige Retries. Metrik: 0 verschwendete Aufrufe im Test. Test: `tests/test_engine.py::test_non_retryable_backend_error_stops_immediately`.
- [x] **I-80 Teilergebnis-Wiederverwendung:** gleiche Teilschritte aus früheren Aufgaben per Hash wiederfinden. Metrik: Tokenersparnis bei wiederholten Zielen. Test: `tests/test_engine.py::test_partial_result_cache_saves_tokens_on_repeat`.
- [x] **I-81 Deterministischer Integrator mit Lückenmarkierung:** fehlende/leere Teile werden als `partN=UNVERIFIED` markiert statt leer. Metrik: Format `partN=...` bleibt parsebar.
- [x] **I-82 Aufgaben-Tags:** optionale Metadaten für Filter/Reports. Metrik: `status --tag`. Test: `tests/test_cli.py::test_task_tags_status_filter_exact`.
- [x] **I-83 Plan-Visualisierung:** `plan show <task_id>` als ASCII-DAG mit Status. Metrik: Topologie korrekt. Test: `tests/test_cli.py::test_plan_show_dag_and_trace_retry_reason`.
- [x] **I-84 Engine-Trockenlauf mit Teilreport:** zeigt, welche Teilschritte ohne Budget fehlen. Metrik: Budgetdiagnose vor Resume. Test: `tests/test_engine.py::test_dry_run_includes_per_subtask_estimates`.
- [x] **I-85 Nachvollziehbare Seed-Ableitung:** Seed-Herkunft im Attempt loggen. Metrik: identischer Seed reproduziert Antwort. Test: `tests/test_engine.py::test_identical_seed_reproduces_answer_and_logs_origin`.

## F — Evaluation, Benchmark, Statistik (86–100)

- [x] **I-86 Korpus auf ≥ 100 Aufgaben erweitern:** 72 neue Aufgaben (12 Dev, 60 Test) mit fester Ground Truth; 100 gesamt (20 Dev/80 Test). Metrik: Integritätstests + Ground-Truth-Test 100/100 gelöst.
- [x] **I-87 Mehrere Seeds im Benchmark:** `benchmark --seeds 1,2,3,4,5`; Varianzbericht mit Mittel, Std, Min/Max und 95-%-CI. Metrik: `benchmark_multiseed.json`, `BENCHMARKS_MULTISEED.md`.
- [x] **I-88 Signifikanztest im Bericht:** Bootstrap-/Permutationstest für Systemunterschiede. Metrik: p-Wert mit Korrekturhinweis. Test: `tests/test_benchmarks.py::test_category_bootstrap_ci_and_overlap`.
- [x] **I-89 Kategorie-Bootstrap-CI:** Unsicherheit je Kategorie getrennt. Metrik: Bericht zeigt Überlappung. Test: `tests/test_benchmarks.py::test_category_bootstrap_ci_and_overlap`.
- [x] **I-90 Offline-Benchmark-Snapshot-Vergleich:** `benchmark --compare alt.json` markiert Regressionen. Metrik: Exit 1 bei > 2 % Tokenanstieg, Erfolgs-/Qualitätsabfall; Unit- und CLI-Test.
- [x] **I-91 Ground-Truth-Validierungstest:** jede Korpusaufgabe gegen Verifier/Grader prüfen. Metrik: 28/28 Aufgaben vom Offline-Agenten mit Score 1,0 gelöst.
- [x] **I-92 Leakage-Check für Freitext:** Antwort darf nicht in Aufgabenstellung stehen. Metrik: Test schlägt bei Leak fehl. Test: `tests/test_benchmarks.py::test_freetext_leakage_check_fails_on_leak`.
- [x] **I-93 Benchmark-Zeitlimit:** pro Aufruf und gesamt, Pause statt Hänger. Metrik: Abbruch innerhalb 2 s im Test. Test: `tests/test_benchmarks.py::test_task_and_total_timeout_abort_under_two_seconds`.
- [x] **I-94 Latenz-Perzentile:** p50/p90/p95 in `summarize_records` und im Markdown-Bericht. Metrik: interpolierte Perzentile getestet.
- [x] **I-95 Kostenkalibrierung Online:** Vergleich konfigurierter Preise mit echten Usage-Werten. Metrik: Bericht weist Abweichung aus. Test: `tests/test_benchmarks.py::test_cost_calibration_reports_deviation`.
- [x] **I-96 Online-Evaluation mit mehreren Wiederholungen:** `--repeats 3` mit Stabilitätsmetriken. Metrik: `pass^3`, Konsistenz, CI. Test: `tests/test_benchmarks.py::test_category_bootstrap_ci_and_overlap`.
- [x] **I-97 Freitext-Rubric-Erweiterung:** 10 weitere Aufgaben (FT-11 bis FT-20) mit deterministischen Regeln; Standard-Onlinesatz jetzt 40 Aufgaben. Metrik: Integritätstest bestanden.
- [x] **I-98 Kleine Modell-Benchmarks isoliert:** T-C1..T-C4 einzeln auswertbar (`--only`). Metrik: reproduzierbarer Teilbericht. Test: `tests/test_cli.py::test_benchmark_only_timeouts_and_jsonl_flags`.
- [x] **I-99 Experiment-Archiv:** jede Iteration schreibt JSON mit Hypothese, Änderung, Messwerten. Metrik: Skript erzeugt konsistentes Schema. Test: `tests/test_experiments.py`.
- [x] **I-100 Reproduzierbarkeitsmanifest:** Hashes von Code, Korpus und Ergebnissen in einem Bericht. Metrik: `scripts/reproduce_check.py` erkennt Abweichungen. Test: `tests/test_reproducibility.py::test_manifest_roundtrip_and_mismatch_detection`.

## Umsetzungsregeln für jeden Batch

1. Höchstens 5–10 zusammenhängende Ideen pro Iteration; kleine Commits.
2. Vorher Metrik und Abbruchkriterium festlegen; keine nachträgliche Testauswahl.
3. Jede Idee braucht Tests und ein Experiment/Protokoll, wo eine Zahl behauptet wird.
4. Negative Ergebnisse werden dokumentiert, nicht als Erfolg umgedeutet.
5. `python3 -m unittest discover -s tests` und Offline-Benchmark müssen grün bleiben.
