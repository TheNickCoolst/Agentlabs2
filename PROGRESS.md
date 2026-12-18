# PROGRESS

## Aktueller Stand

- **Datum:** 2026-12-18 (UTC)
- **Version:** 0.1.0, Iteration 4; Python-Standardbibliothek, keine externen Laufzeitabhängigkeiten
- **Branch:** `freebuff/bf7df2327b0d6c551b520f81`
- **Commits:** `4dd0a81` (Doku-Fix nach Iteration 2), `7e6417b` (Iteration 2: Prompt-Scoping, Reporting, Benchmark, Abschlussbericht), `8a9755e` (Kern + 96 Tests). Iteration 3 und 4 werden im aktuellen Arbeitsstand committet; Details mit `git log --oneline`.
- **Tests:** 111/111 bestanden, Laufzeit ca. 10–11 s (`python3 -m unittest discover -s tests`)
- **Benchmark:** finaler Lauf nach Iteration 4 abgeschlossen; Rohdaten `benchmarks/results/benchmark.json`, Bericht `BENCHMARKS.md`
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
- **Tests:** Neue Tests in `tests/test_engine.py` (paralleler 3-Worker-Task mit 1500-Token-Limit: höchstens 2 Aufrufe, genutzte Tokens ≤ 1500, Pause, Resume erfolgreich; Kostentest) und `tests/test_prompts_router.py` (`cost_upper_bound`). **111/111 Tests bestanden (10,353 s; letzter Lauf 11,368 s).**
- **Finaler Benchmark (Iteration 4, Seed 20261218):** `agentlab` 100 % Erfolg, Qualität 1,000, 301,90 Tokens/Aufgabe, 2,10 Modellaufrufe, 2,60 Agenten; `agentlab_serial` 301,90; `agentlab_v0` 392,68; `single` 50 %, 95,25. Latenzen dieses Laufs lagen höher als im vorigen Lauf (geteilte VM); Tokens und Erfolg sind stabil. Details in `BENCHMARKS.md`.
- **Weitere Dateien:** `benchmarks/results/benchmark_iteration3.json` archiviert; finale Rohdaten `benchmarks/results/benchmark.json`.

### Iteration 5 — Dokumentation, Quellcode-Anlage, Checkpoint (in Arbeit)

- `MISSION.md`, `ARCHITECTURE.md`, `PROGRESS.md`, `EXPERIMENTS.md`, `KNOWLEDGE.md`, `ERRORS.md`, `ROADMAP.md`, `README.md`, `REPORT.md` auf Iteration 4 aktualisiert.
- `SOURCE_CODE.md` wird mit `scripts/build_report.py` neu erzeugt.
- Offene Punkte: siehe `ROADMAP.md` (R-01, R-02, R-04, R-06 Teil 2, R-07 bis R-11).

## Was verifiziert wurde

| Prüfung | Ergebnis |
|---|---|
| `python3 -m unittest discover -s tests` | 111 Tests bestanden, 0 Fehler (ca. 10–11 s; letzte Läufe 10,353 s und 11,368 s) |
| vollständiger Benchmark (3 Wiederholungen, Test-Split) | abgeschlossen, 240 Records, JSON + `BENCHMARKS.md` |
| Evolutions-Stabilität (5 Seeds, 3 Wiederholungen, 6 Kandidaten) | 5/5 `lean-exploration`, 5/5 `lean-fixed-base`, 5/5 Endpolicy `fixed_base` |
| Skalierbarkeit (2–32 Teile, Breiten 1/4/8, 2 Wiederholungen) | 30/30 Läufe erfolgreich, Daten im Benchmark-JSON |
| Budgetreservierung | Unit-Tests für Token/Kosten; paralleler 3-Worker-Test ohne Überschreitung; Pause und Resume |
| Lehren-Deduplizierung | Tests: eine Lehre pro Signatur, neueste Auflösung bevorzugt, unaufgelöstes Muster bleibt sichtbar |
| `python3 -m pip wheel . --no-build-isolation --no-deps` | erfolgreich nach Iteration 4: `agentlab-0.1.0-py3-none-any.whl`, 73.440 Bytes |
| CLI-Rauchtest (Run, Pause, Resume, Queue, Status, Trace, Knowledge, Policy) | durch `tests/test_cli.py` abgedeckt, bestanden |

## Was nicht verifiziert wurde

- Kein Lauf gegen ein echtes lokales oder gehostetes LLM; Online-Adapter nur gegen lokalen Test-HTTP-Server getestet.
- Kein `pip install -e .` in der Systemumgebung (PEP 668) und keine vollständige Editable-Installation in einer venv (kein `setuptools` in der VM-venv); Wheel-Build ist verifiziert.
- Keine Container-Isolation, keine echten Multi-Prozess-Lasttests auf einer gemeinsamen SQLite-Datei.
- Keine statistische Signifikanzanalyse; Stichprobe klein. Latenzwerte streuen auf der geteilten VM zwischen Läufen deutlich.
- Kein Test mit kostenpflichtigem Online-Modell; Kostenreservierung ist mit Offline-Backend und Fake-Kostenprofil getestet.

## Wiederaufnahme nach Unterbrechung

1. Repository-Zustand prüfen: `git status`, `git log --oneline -6`.
2. Tests: `python3 -m unittest discover -s tests` (111 Tests, ca. 10 s).
3. Offene Aufgaben: `ROADMAP.md` lesen; höchste Priorität wählen und eine messbare Hypothese formulieren.
4. Falls eine konkrete AgentLab-Aufgabe unterbrochen wurde: `python3 -m agentlab status`, dann `python3 -m agentlab resume <task_id> --max-steps 20` (bei Token-/Kosten-/Agentenpause zusätzlich das entsprechende Limit erhöhen). Queue: `queue list`, `queue work --limit 20`.
5. Benchmark nach Änderungen mit dem Befehl in `EXPERIMENTS.md` wiederholen; Ergebnisse in `EXPERIMENTS.md`, `PROGRESS.md`, `ERRORS.md`, `ROADMAP.md` nachführen; Git-Zwischenstand erstellen.

## Bekannte offene Punkte (Kurzfassung)

- Evaluation mit echten LLMs und externen Benchmarks (R-01, R-04).
- Gehärtete Container-Sandbox (R-02).
- Prompt-Optimierung mit stochastischen Modellen (R-05).
- Gedächtnisrelevanz und -gewichtung (R-06 Teil 2).
- Hierarchische Replanung und Multi-Prozess-Betrieb (R-07, R-08).
- Budgetreservierung für LLM-Planer und Online-Kalibrierung (R-10 Teil 2).
