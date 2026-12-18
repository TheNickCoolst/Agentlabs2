# PROGRESS

## Aktueller Stand

- **Datum:** 2026-12-18 (UTC)
- **Version:** 0.1.0, lauffähige Python-Standardbibliothek, keine externen Laufzeitabhängigkeiten
- **Branch:** `freebuff/bf7df2327b0d6c551b520f81`
- **Letzter Code-Commit:** `8a9755e` (Kern + 96 Tests). Iteration 2 (Scope-Optimierung, Reporting, zusätzliche Tests) und diese Dokumentation werden im Abschluss-Commit gesichert; Details mit `git log --oneline`.
- **Tests:** 100/100 bestanden, Laufzeit ca. 5,6 s (`python3 -m unittest discover -s tests`)
- **Benchmark:** finaler Lauf abgeschlossen; Rohdaten `benchmarks/results/benchmark.json`, Bericht `BENCHMARKS.md`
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
- Benchmark Iteration 1: AgentLab 100 % vs. Einzelagent 50 % auf dem Test-Split; 392,15 Tokens/Aufgabe; Policy-Evolution adoptierte `explore={}` (Dev-Tokens 426,25 → 354,12 im ersten Lauf; spätere Läufe mit Scope-Prompt: 373,38 → 301,25).
- Schwachstelle entdeckt: Tokens wachsen bei n Teilen überlinear (32 Teile: 14.787,5 Tokens), weil jeder Worker das vollständige Gesamtziel im Prompt trägt.
- Rohdaten archiviert: `benchmarks/results/benchmark_iteration1.json`.

### Iteration 2 — Prompt-Scoping, Reporting, zusätzliche Tests (abgeschlossen)

- Worker erhalten bei strukturierten Multi-Part-Aufgaben nur einen kompakten Scope statt des gesamten nummerierten Ziels; Gesamtziel bleibt für Planung und Code-Spezifikation.
- Reporting erweitert: Median-Latenz, dynamische Skalierbarkeitsbeobachtung, Hinweis zur Sandbox-dominierten mittleren Latenz.
- Neuer Test für Prompt-Scoping; Lasttest prüft nun zusätzlich die lineare Tokengrenze (< 4.500 Tokens bei 24 Teilen).
- Finaler Benchmark: AgentLab 100 % Erfolg, 325,48 Tokens/Aufgabe, Median-Latenz 4,07 ms; Skalierbarkeit 32 Teile 3.967 Tokens (Breite 1) bei 29,25 ms, Breite 4 bei 22,40 ms.
- Verbesserung Iteration 1 → 2 bei `agentlab`: Tokens/Aufgabe 392,15 → 325,48 (−17,0 %), `multi_part` 581,77 → 448,17 (−23,0 %), 32 Teile 14.787,5 → 3.967,0 (−73,2 %), Erfolgsquote unverändert 100 %.
- Zusätzliche Tests für parallele Kandidatenwahl und Crash-Recovery; Imports bereinigt; 100/100 Tests grün.
- 24-Teile-DAG-Test und HTTP-Adapter-Test ohne Ressourcenwarnung.

### Iteration 3 — Dokumentation, Quellcode-Anlage, Checkpoint (in Arbeit)

- `README.md`, `REPORT.md`, `SOURCE_CODE.md` und diese Gedächtnisdateien erstellt.
- Quellcode-Anlage automatisiert über `scripts/build_report.py`.
- Offene Punkte: `ROADMAP.md`.

## Was verifiziert wurde

| Prüfung | Ergebnis |
|---|---|
| `python3 -m unittest discover -s tests` | 100 Tests bestanden, 0 Fehler (ca. 5,6 s) |
| vollständiger Benchmark (3 Wiederholungen, Test-Split) | abgeschlossen, 240 Records, JSON + `BENCHMARKS.md` |
| Skalierbarkeit (2–32 Teile, Breiten 1/4/8, 2 Wiederholungen) | 30/30 Läufe erfolgreich, Daten im Benchmark-JSON |
| Evolution (6 Kandidaten, isolierte Subprozesse) | 1 Adoption, 6 Experimente gespeichert, Ergebnis im Benchmark-JSON |
| `python3 -m pip wheel . --no-build-isolation --no-deps` | erfolgreich, `agentlab-0.1.0-py3-none-any.whl` |
| CLI-Rauchtest (Run, Pause, Resume, Queue, Status, Trace, Knowledge, Policy) | durch `tests/test_cli.py` abgedeckt, bestanden |

## Was nicht verifiziert wurde

- Kein Lauf gegen ein echtes lokales oder gehostetes LLM; Online-Adapter nur gegen lokalen Test-HTTP-Server getestet.
- Kein `pip install -e .` in der Systemumgebung (PEP 668) und keine vollständige Editable-Installation in einer venv (kein `setuptools` in der VM-venv); Wheel-Build ist verifiziert.
- Keine Container-Isolation, keine echten Multi-Prozess-Lasttests auf einer gemeinsamen SQLite-Datei.
- Keine statistische Signifikanzanalyse; Stichprobe klein.

## Wiederaufnahme nach Unterbrechung

1. Repository-Zustand prüfen: `git status`, `git log --oneline -5`.
2. Tests: `python3 -m unittest discover -s tests`.
3. Offene Aufgaben: `ROADMAP.md` lesen; höchste Priorität wählen und eine messbare Hypothese formulieren.
4. Falls eine konkrete AgentLab-Aufgabe unterbrochen wurde: `python3 -m agentlab status`, dann `python3 -m agentlab resume <task_id> --max-steps 20` (bei Token-/Kosten-/Agentenpause zusätzlich das entsprechende Limit erhöhen). Queue: `queue list`, `queue work --limit 20`.
5. Benchmark nach Änderungen mit dem Befehl in `EXPERIMENTS.md` wiederholen; Ergebnisse in `EXPERIMENTS.md`, `PROGRESS.md`, `ERRORS.md`, `ROADMAP.md` nachführen; Git-Zwischenstand erstellen.

## Bekannte offene Punkte (Kurzfassung)

- Gate-Stabilität bei Latenzrauschen (R-03).
- Evaluation mit echten LLMs und externen Benchmarks (R-01, R-04).
- Gehärtete Container-Sandbox (R-02).
- Prompt-Optimierung mit stochastischen Modellen (R-05).
- Speicherverdichtung und Relevanzbewertung (R-06).
- Hierarchische Replanung und Multi-Prozess-Betrieb (R-07, R-08).
