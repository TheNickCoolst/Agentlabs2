# PROGRESS

## Aktueller Stand

- **Datum:** 2026-12-18 (UTC)
- **Version:** 0.1.0, Iteration 6; Python-Standardbibliothek, keine externen Laufzeitabhängigkeiten
- **Branch:** `freebuff/bf7df2327b0d6c551b520f81`
- **Commits:** `f250ac3` Initial commit, `8a9755e` Kern + 96 Tests, `7e6417b` Iteration 2, `4dd0a81` Doku-Fix, `c897967` Iteration 3 + 4, `1773473` Iteration 5 (Plan-Reparatur, Lehren-Nützlichkeit, Planerbudget, Bootstrap-Intervalle), `5a5744b` Iteration 6 (R-01 Online-Evaluation mit echtem lokalen LLM).
- **Tests:** 133/133 bestanden, Laufzeit ca. 14 s (`python3 -m unittest discover -s tests`)
- **Benchmark:** Offline-Referenz `benchmarks/results/benchmark.json` / `BENCHMARKS.md` (Iteration 5, unverändert); echte lokale LLM-Evaluation `benchmarks/results/benchmark_online.json` / `BENCHMARKS_ONLINE.md` (Iteration 6, 60 Records).
- **Resumierbarkeit:** keine laufenden Hintergrundprozesse, keine offenen Jobs im Projekt-Home; alle Benchmarks liefen in temporären Verzeichnissen. Lokaler Modellserver und Modell liegen ignoriert unter `.llm/` und sind nach einem Neustart manuell zu starten.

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
- **Gefundene Fehler/Lücken:** E-20 Code-Fences abgelehnt (behoben), E-21 zu dichter Single-Format-Hinweis (behoben), E-22 LLM-Planer fehlklassifiziert/überzerlegt Freitext (teilweise gemildert, offen), E-23 `print` in Sandbox blockiert (offen); `general`-Verifier nur nicht-leer (Eskalation kann falsche Antworten als verifiziert markieren). Details in `ERRORS.md`.
- **Tests:** Neue Datei `tests/test_online_eval.py` (8 Tests: Freitextintegrität, Rubric-Grading, Code-Fences, Nur-Online-Router, Adapter-Hinweise, Fake-Server-Benchmark, Fehlkonfiguration, Abwärtskompatibilität der Kennzahlen), Erweiterung in `tests/test_prompts_router.py`. **133/133 Tests bestanden (14,2 s).**
- **Rohdaten/Bericht:** `benchmarks/results/benchmark_online.json`, `BENCHMARKS_ONLINE.md`. Modellserver nach dem Lauf beendet; die Dateien unter `.llm/` sind nicht versioniert.

## Was verifiziert wurde

| Prüfung | Ergebnis |
|---|---|
| `python3 -m unittest discover -s tests` | 133 Tests bestanden, 0 Fehler (ca. 14 s) |
| Online-Evaluation mit echtem lokalen LLM (Qwen2.5-1.5B-Instruct, 30 Aufgaben, 1 Wiederholung) | abgeschlossen, 60 Records, echte Usage-Tokens, JSON + `BENCHMARKS_ONLINE.md`, 0 USD API-Kosten |
| vollständiger Offline-Benchmark (3 Wiederholungen, Test-Split) | abgeschlossen, 240 Records, JSON + `BENCHMARKS.md`, Bootstrap-CI |
| Evolutions-Stabilität (5 Seeds, 3 Wiederholungen, 6 Kandidaten) | 5/5 `lean-exploration`, 5/5 `lean-fixed-base`, 5/5 Endpolicy `fixed_base` |
| Skalierbarkeit (2–32 Teile, Breiten 1/4/8, 2 Wiederholungen) | 30/30 Läufe erfolgreich, Daten im Benchmark-JSON |
| Budgetreservierung Worker | Unit-Tests für Token/Kosten; paralleler 3-Worker-Test ohne Überschreitung; Pause und Resume |
| Budgetreservierung Planer | 100-Token- und 0,001-USD-Budget pausieren vor dem Planeraufruf; Resume plant und schließt ab |
| Plan-Reparatur | Unit-Tests + Engine-Szenarien; simuliertes Planerversagen 0 % → 100 % auf 16 Aufgaben; Deckel `max_replans` geprüft |
| Lehren-Deduplizierung und -Gewichtung | eine Lehre pro Signatur, hilfreiche vor schädlicher, schädliche pensioniert und entfernt; Engine verbucht Ausgänge |
| Bootstrap-Konfidenzintervalle | deterministisch, umschließen den Mittelwert, in Benchmark-Zusammenfassung und Bericht |
| `python3 -m pip wheel . --no-build-isolation --no-deps -w dist/` | erfolgreich nach Iteration 6: `agentlab-0.1.0-py3-none-any.whl`, 88.757 Bytes |
| CLI-Rauchtest (Run, Pause, Resume, Queue, Status, Trace, Knowledge, Policy) | durch `tests/test_cli.py` abgedeckt, bestanden |

## Was nicht verifiziert wurde

- Kein Lauf mit einem größeren, gehosteten oder kostenpflichtigen LLM; die Online-Messung nutzt ein kleines quantisiertes CPU-Modell, 30 Aufgaben und eine Wiederholung. Keine statistische Signifikanz (Konfidenzintervalle überlappen); keine Mehrfach-Seed-Varianz online.
- `general` hat weiterhin keinen inhaltlichen Prüfer; `escalate_general` kann falsche Antworten als verifiziert durchlassen. Plan-Reparatur und Lehren-Gewichtung sind mit echtem LLM beobachtet, aber nicht isoliert (mit/ohne) gemessen.
- Kein `pip install -e .` in der Systemumgebung (PEP 668) und keine vollständige Editable-Installation in einer venv (kein `setuptools` in der VM-venv); Wheel-Build ist verifiziert.
- Keine Container-Isolation, keine echten Multi-Prozess-Lasttests auf einer gemeinsamen SQLite-Datei; Sandbox blockiert `print` (T-C3).
- Bootstrap-Intervalle vorhanden, aber keine Signifikanztests und keine Korrektur für multiples Testen; Stichprobe klein (offline 20 Testaufgaben, online 30 Aufgaben).
- Kein Test mit kostenpflichtigem Online-Modell; Reservierung ist mit Offline-Backend und skriptgesteuertem Fake-Kostenprofil getestet; Kalibrierung der Schätzung an echte Provider-Usage und Tages-/Projektlimits offen (echte Usage wird online gemessen und berichtet).
- Wirkung der Lehren-Gewichtung auf echte Modellqualität (Übertragungsgewinn) nicht isoliert gemessen.

## Wiederaufnahme nach Unterbrechung

1. Repository-Zustand prüfen: `git status`, `git log --oneline -6`.
2. Tests: `python3 -m unittest discover -s tests` (133 Tests, ca. 14 s).
3. Offene Aufgaben: `ROADMAP.md` lesen; höchste Priorität wählen und eine messbare Hypothese formulieren.
4. Falls eine konkrete AgentLab-Aufgabe unterbrochen wurde: `python3 -m agentlab status`, dann `python3 -m agentlab resume <task_id> --max-steps 20` (bei Token-/Kosten-/Agentenpause zusätzlich das entsprechende Limit erhöhen; bei `planner_pending` genügt ein ausreichendes Budget). Queue: `queue list`, `queue work --limit 20`.
5. Benchmark nach Änderungen mit dem Befehl in `EXPERIMENTS.md` wiederholen; online zuerst `.llm/llama/llama-b13435/llama-server` mit dem Modell unter `.llm/models/` starten (siehe `BENCHMARKS_ONLINE.md`), danach `python3 -m agentlab benchmark-online ...`; Experimente mit `python3 scripts/experiment_iteration5.py`; Ergebnisse in `EXPERIMENTS.md`, `PROGRESS.md`, `ERRORS.md`, `ROADMAP.md` nachführen; Git-Zwischenstand erstellen.

## Bekannte offene Punkte (Kurzfassung)

- Größere/gehostete LLMs, mehr Wiederholungen/Aufgaben und belastbare Statistik; `general`-Verifikation; LLM-Planerqualität (R-01 Rest, R-04, R-05).
- Gehärtete Container-Sandbox und Klärung der `print`-Regel (R-02, E-23).
- Prompt-Optimierung mit stochastischen Modellen (R-05).
- Lehren-Übertragungsgewinn mit echtem Modell, zeitliche Abwertung, Embedding-Suche (R-06 Teil 3).
- Hierarchische Replanung mit echtem LLM (R-07 Teil 2), Multi-Prozess-Betrieb (R-08), Dauerbetrieb (R-09).
- Kalibrierung der Token-Schätzung, Tages-/Projekt-Kostenlimits (R-10 Teil 3).
