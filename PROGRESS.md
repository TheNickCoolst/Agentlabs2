# PROGRESS

## Aktueller Stand

- **Datum:** 2026-12-18 (UTC)
- **Version:** 0.1.0, Iteration 5; Python-Standardbibliothek, keine externen Laufzeitabhängigkeiten
- **Branch:** `freebuff/bf7df2327b0d6c551b520f81`
- **Commits:** `f250ac3` Initial commit, `8a9755e` Kern + 96 Tests, `7e6417b` Iteration 2, `4dd0a81` Doku-Fix, `c897967` Iteration 3 + 4, `1773473` Iteration 5 (Plan-Reparatur, Lehren-Nützlichkeit, Planerbudget, Bootstrap-Intervalle).
- **Tests:** 125/125 bestanden, Laufzeit ca. 10,7–11,1 s (`python3 -m unittest discover -s tests`)
- **Benchmark:** finaler Lauf nach Iteration 5 abgeschlossen; Rohdaten `benchmarks/results/benchmark.json`, Bericht `BENCHMARKS.md` (mit Bootstrap-Konfidenzintervallen); Iteration 4 archiviert als `benchmark_iteration4.json`
- **Resumierbarkeit:** keine laufenden Hintergrundprozesse, keine offenen Jobs im Projekt-Home; alle Benchmarks liefen in temporären Verzeichnissen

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

## Was verifiziert wurde

| Prüfung | Ergebnis |
|---|---|
| `python3 -m unittest discover -s tests` | 125 Tests bestanden, 0 Fehler (ca. 10,7–11,1 s) |
| vollständiger Benchmark (3 Wiederholungen, Test-Split) | abgeschlossen, 240 Records, JSON + `BENCHMARKS.md`, Bootstrap-CI |
| Evolutions-Stabilität (5 Seeds, 3 Wiederholungen, 6 Kandidaten) | 5/5 `lean-exploration`, 5/5 `lean-fixed-base`, 5/5 Endpolicy `fixed_base` |
| Skalierbarkeit (2–32 Teile, Breiten 1/4/8, 2 Wiederholungen) | 30/30 Läufe erfolgreich, Daten im Benchmark-JSON |
| Budgetreservierung Worker | Unit-Tests für Token/Kosten; paralleler 3-Worker-Test ohne Überschreitung; Pause und Resume |
| Budgetreservierung Planer | 100-Token- und 0,001-USD-Budget pausieren vor dem Planeraufruf; Resume plant und schließt ab |
| Plan-Reparatur | Unit-Tests + Engine-Szenarien; simuliertes Planerversagen 0 % → 100 % auf 16 Aufgaben; Deckel `max_replans` geprüft |
| Lehren-Deduplizierung und -Gewichtung | eine Lehre pro Signatur, hilfreiche vor schädlicher, schädliche pensioniert und entfernt; Engine verbucht Ausgänge |
| Bootstrap-Konfidenzintervalle | deterministisch, umschließen den Mittelwert, in Benchmark-Zusammenfassung und Bericht |
| `python3 -m pip wheel . --no-build-isolation --no-deps -w dist/` | erfolgreich nach Iteration 5: `agentlab-0.1.0-py3-none-any.whl`, 77.045 Bytes |
| CLI-Rauchtest (Run, Pause, Resume, Queue, Status, Trace, Knowledge, Policy) | durch `tests/test_cli.py` abgedeckt, bestanden |

## Was nicht verifiziert wurde

- Kein Lauf gegen ein echtes lokales oder gehostetes LLM; Online-Adapter nur gegen lokalen Test-HTTP-Server getestet. Plan-Reparatur und Lehren-Gewichtung sind mit simuliertem Planer bzw. kontrolliertem Speicherexperiment belegt, nicht mit echtem Modell.
- Kein `pip install -e .` in der Systemumgebung (PEP 668) und keine vollständige Editable-Installation in einer venv (kein `setuptools` in der VM-venv); Wheel-Build ist verifiziert.
- Keine Container-Isolation, keine echten Multi-Prozess-Lasttests auf einer gemeinsamen SQLite-Datei.
- Bootstrap-Intervalle vorhanden, aber keine Signifikanztests und keine Korrektur für multiples Testen; Stichprobe klein (20 Testaufgaben).
- Kein Test mit kostenpflichtigem Online-Modell; Reservierung ist mit Offline-Backend und skriptgesteuertem Fake-Kostenprofil getestet; Kalibrierung an echten Provider-Usage offen.
- Wirkung der Lehren-Gewichtung auf echte Modellqualität (Übertragungsgewinn) nicht gemessen.

## Wiederaufnahme nach Unterbrechung

1. Repository-Zustand prüfen: `git status`, `git log --oneline -6`.
2. Tests: `python3 -m unittest discover -s tests` (125 Tests, ca. 11 s).
3. Offene Aufgaben: `ROADMAP.md` lesen; höchste Priorität wählen und eine messbare Hypothese formulieren.
4. Falls eine konkrete AgentLab-Aufgabe unterbrochen wurde: `python3 -m agentlab status`, dann `python3 -m agentlab resume <task_id> --max-steps 20` (bei Token-/Kosten-/Agentenpause zusätzlich das entsprechende Limit erhöhen; bei `planner_pending` genügt ein ausreichendes Budget). Queue: `queue list`, `queue work --limit 20`.
5. Benchmark nach Änderungen mit dem Befehl in `EXPERIMENTS.md` wiederholen; Experimente mit `python3 scripts/experiment_iteration5.py`; Ergebnisse in `EXPERIMENTS.md`, `PROGRESS.md`, `ERRORS.md`, `ROADMAP.md` nachführen; Git-Zwischenstand erstellen.

## Bekannte offene Punkte (Kurzfassung)

- Evaluation mit echten LLMs und externen Benchmarks (R-01, R-04 Corpus).
- Gehärtete Container-Sandbox (R-02).
- Prompt-Optimierung mit stochastischen Modellen (R-05).
- Lehren-Übertragungsgewinn mit echtem Modell, zeitliche Abwertung, Embedding-Suche (R-06 Teil 3).
- Hierarchische Replanung mit echtem LLM (R-07 Teil 2), Multi-Prozess-Betrieb (R-08), Dauerbetrieb (R-09).
- Kalibrierung der Token-Schätzung, Tages-/Projekt-Kostenlimits (R-10 Teil 3).
