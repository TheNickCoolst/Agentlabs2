# MISSION

## Auftrag

AgentLab soll ein ausführbares, zuverlässiges und selbstoptimierendes Multi-Agenten-System sein, das komplexe Aufgaben zerlegt, spezialisierte Agenten dynamisch erzeugt, Lösungswege parallel prüft, Fehler erkennt und behebt, Erfahrungen dauerhaft speichert und seine Ressourcen anhand messbarer Ergebnisse optimiert.

Der aktuelle Stand ist **Version 0.1.0** (18. Dezember 2026, Iteration 5). Der Schwerpunkt liegt auf einer belastbaren, deterministischen Orchestrierungsschicht mit austauschbaren Modell-Backends, nicht auf einem bestimmten kommerziellen LLM.

## Leitprinzipien

1. **Erst messen, dann behaupten.** Jede Leistungsaussage muss auf aufgezeichneten Läufen beruhen. Es werden keine Testergebnisse, Quellen oder Messwerte erfunden.
2. **Kontrolle außen, Kreativität innen.** Die äußere Schleife (Planung, Budgets, Zustandsmaschine, Verifikation, Integration) ist deterministisch und prüfbar. Modellaufrufe dürfen stochastisch sein.
3. **Unabhängig verifizieren.** Kein Agent bewertet seine eigene Lösung als korrekt. Jeder Schritt wird mit einem separaten, deterministischen Prüfer oder Sandbox-Test überprüft.
4. **Fehler sind Trainingsdaten.** Fehlschläge werden mit stabilen Signaturen gespeichert; erfolgreiche Korrekturen werden als Lehren in spätere Prompts eingespeist. Pro Signatur wird die neueste aufgelöste Lehre bevorzugt und nicht mit dem Fehlermuster dupliziert.
5. **Standardmäßig kostenlos und lokal.** Das Standard-Backend ist ein deterministisches Offline-Referenzmodell ohne Netzwerk und ohne API-Schlüssel. Kostenpflichtige Modelle sind opt-in und budgetgesperrt.
6. **Isolation vor Selbstveränderung.** Policy-Verbesserungen laufen in frischen Subprozessen mit bereinigter Umgebung und temporärem Arbeitsverzeichnis. Nur Kandidaten, die den Annahme-Gate bestehen, werden aktiv. Latenz wird gepaart und über mehrere Wiederholungen gemessen.
7. **Fortsetzbarkeit ist Teil der Funktion.** Jeder Schritt wird in SQLite gespeichert. Pausierte, unterbrochene oder fehlgeschlagene Aufgaben können ohne Verlust abgeschlossener Teilarbeit fortgesetzt werden.
8. **Ehrliche Grenzen.** Der Benchmark prüft Orchestrierungsmechanik mit einem begrenzten Offline-Modell. Er ist kein Nachweis, dass Multi-Agenten mit Frontier-LLMs grundsätzlich besser sind als Einzelagenten.

## Anforderungen und Umsetzungsstand

| Anforderung | Umsetzung | Nachweis |
|---|---|---|
| Aufgaben analysieren und zerlegen | Deterministischer Planner für strukturierte Aufgaben, Code-Spezifikationen und nummerierte Teile; optionaler LLM-Planner mit strikter JSON- und DAG-Validierung; deterministische Plan-Reparatur fehlgeschlagener Teilschritte (`reclassify`, `split`, `escalate_general`) mit Deckel `max_replans` | `agentlab/planner.py`, `tests/test_planner.py`, `tests/test_replan.py`, `tests/test_engine.py` |
| Spezialisierte Agenten dynamisch erstellen | `AgentFactory` erzeugt pro Teilschritt Rolle, Prompt und minimale Tool-Liste | `agentlab/agents.py` |
| Ansätze parallel untersuchen | DAG-parallele Ausführung; Best-of-k-Kandidaten pro Teilschritt mit verschiedenen Prompt-Varianten | `agentlab/engine.py`, `agentlab/agents.py`, `tests/test_engine.py` |
| Ergebnisse vergleichen | Unabhängige Verifikation, Mehrheitsvotum unter verifizierten Kandidaten, deterministische Integration | `agentlab/verification.py`, `Worker._choose_verified` |
| Fehler erkennen und beheben | Verifier-Feedback, begrenzte Wiederholungen, nicht-wiederholbare Fehler stoppen sofort; Plan-Reparatur bei Teilschrittfehlschlag | `FlakyBackend`-Tests, `tests/test_replan.py`, `ERRORS.md` |
| Wissen dauerhaft speichern | SQLite: Aufgaben, Pläne, Versuche, Ereignisse, Reflexionen, Fehlermuster, Lehren-Erfolgsbilanz, Wissen, Statistiken, Experimente, Jobs | `agentlab/store.py`, `tests/test_store.py` |
| Aus Fehlern lernen | Fehlersignaturen, Fix-Hinweise, deduplizierte Lehren in Folge-Prompts; Nutzungsgewichtung nach erfolgreichen Folgeversuchen, Pensionierung schädlicher Lehren | `Memory.lessons`, `Store.lessons_with_keys`, `tests/test_store.py`, `tests/test_engine.py` |
| Prompts messbar optimieren | UCB1 über vier Prompt-Varianten; Erfolg und Teilpunkte werden pro Rolle/Variante persistiert; Policy-Evolution wählt UCB oder feste Basisvariante anhand gemessener Dev-Kosten | `agentlab/prompts.py`, `agentlab/evolve.py`, `tests/test_prompts_router.py`, `tests/test_evolve.py` |
| Modelle dynamisch auswählen | Router nach geschätzter Qualität, beobachteter Erfolgsquote, Kosten und Latenz; Budgetfilter, Kostenschranke und Fallback bei temporären Fehlern | `agentlab/router.py`, `tests/test_prompts_router.py` |
| Tokens, Kosten, Zeit minimieren | Budget-Guard mit Reservierung vor jedem Modellaufruf (Worker und LLM-Planer), deterministischer Integrator, Kandidatenreduktion durch Evolution, Scope-Optimierung für Worker-Prompts | `BENCHMARKS.md`, `EXPERIMENTS.md`, `tests/test_engine.py`, `tests/test_replan.py` |
| Langfristige Aufgaben, Fortsetzung | Persistente Zustandsmaschine, Step-/Zeit-/Token-/Kosten-/Agentenbudgets, dauerhafte Job-Queue mit automatischer Wieder-Einreihung | `tests/test_engine.py`, `tests/test_cli.py`, `tests/test_load.py` |
| Komponenten isoliert verbessern | Isolierte Policy-Evaluation in Subprozess mit `-I`, bereinigter Umgebung und frischem Home; gepaarte, abwechselnde Baseline/Kandidat-Blöcke; konservativer Gate | `agentlab/evolve.py`, `agentlab/sandbox_worker.py`, `tests/test_evolve.py` |
| Reproduzierbare Benchmarks | 28 Aufgaben mit handgeschriebener Ground Truth, unabhängige Bewertung, feste Seeds, Rohdaten als JSON, 95-%-Bootstrap-Konfidenzintervalle | `agentlab/corpus.py`, `agentlab/benchmarks.py`, `BENCHMARKS.md` |
| Tests | 125 automatisierte Tests: Unit, Integration, Sicherheit, Last, CLI, Evolution, Budgetreservierung, Replanung, Planerbudget, Lehrengewichtung | `python3 -m unittest discover -s tests` |

## Budget- und Sicherheitsregeln

- Standardbackend und alle Tests nutzen ausschließlich lokale, kostenlose Ressourcen. Es wurden keine API-Schlüssel verwendet.
- `max_cost_usd=0` blockiert kostenpflichtige Modelle standardmäßig im Router. Lokale Modelle mit Kosten 0 bleiben erlaubt.
- **Reservierung vor Aufruf:** Jeder Worker-Aufruf und jeder optionale LLM-Planeraufruf reserviert atomar `geschätzte Prompt-Tokens + max_output_tokens` sowie die Worst-Case-Kosten aller derzeit erschwinglichen Modelle. Läuft die Reservierung ins Limit, wird die Aufgabe vor dem Aufruf pausiert (beim Planer mit `planner_pending=true` und erneuter Planung beim Resume). Laufende Aufrufe werden nicht abgebrochen. Bei Online-Modellen können echte Tokenzahlen von der Schätzung abweichen, deshalb sollte für harte Kostengrenzen ein Puffer gesetzt werden.
- Code und Testausdrücke aus Aufgaben werden statisch per AST-Allowlist geprüft und in einem frischen Subprozess mit CPU-, Speicher-, Datei- und Deskriptorlimits ausgeführt. Das ist eine verstärkte Prozessisolation, **kein** Container und kein vollständiger Schutz gegen gezielte Sandbox-Ausbrüche.
- Die Policy-Evolution läuft mit `python -I`, ohne API-Schlüssel in der Umgebung, mit temporärem `HOME`/`TMPDIR` und ausschließlich offline. Sie optimiert Daten (Policy-JSON), keinen beliebigen Code. Ein Container-Sandbox ist eine offene Roadmap-Aufgabe.
- Keine Aktion greift auf unautorisierte Systeme zu oder umgeht Sicherheitsbeschränkungen.

## Erfolgskriterien (Stand 18.12.2026, Iteration 4)

- Ausführbare CLI und Bibliothek ohne externe Laufzeitabhängigkeiten (Python ≥ 3.10, Standardbibliothek).
- 125 von 125 Tests bestanden (Laufzeit ca. 10,7–11,1 s auf der Entwicklungsmaschine; enthalten sind drei Evolutionstests mit isolierten Subprozessen und ein Lasttest).
- Reproduzierbarer Test-Split-Benchmark: AgentLab erreicht 100 % Erfolgsquote gegenüber 50 % des Einzelagenten-Baselines unter demselben Offline-Backend; der Mehraufwand an Tokens beträgt Faktor 3,17 pro Aufgabe, aber nur Faktor 1,58 pro erfolgreicher Lösung (301,90 vs. 190,50).
- Gemessene Verbesserungen: UCB-Kandidatenreduktion durch Evolution (Dev-Tokens 373,4 → 280,1, −25,0 % in zwei angenommenen Schritten), Scope-Optimierung (32 Teile: 14.787,5 → 3.967,0 Tokens, −73,2 %), gefestigter Annahme-Gate (Endpolicy in 5/5 unabhängigen Evolutionsläufen identisch), Reservierung vor Aufruf (paralleler Test und Planer: keine Budgetüberschreitung), Plan-Reparatur (simuliertes Planerversagen: 0 % → 100 % Erfolg auf 16 Aufgaben), Lehren-Pensionierung (Lehren-Tokens 68 → 35 im kontrollierten Experiment).
- 95-%-Bootstrap-Konfidenzintervalle dokumentieren die Unsicherheit der kleinen Stichprobe: `agentlab` Tokens/Aufgabe 239,8–361,6, Erfolgsquote 100 % (gesättigt); `single` Erfolgsquote 30,0–70,0 %.
- Vollständige Offenlegung der Grenzen: kein echter LLM-API-Lauf, kleine Stichprobe, keine OS-Container-Isolation, begrenzter Offline-Sprachumfang, Latenzen maschinenabhängig.

## Nicht-Ziele des aktuellen Stands

- Kein allgemeiner Chatbot und kein Ersatz für ein trainierbares LLM.
- Keine automatische Änderung von Python-Quellcode durch das System selbst; die Selbstoptimierung beschränkt sich auf validierte Policies und Prompt-Auswahl.
- Keine Behauptung statistischer Signifikanz bei 20 Testaufgaben und drei Wiederholungen.
- Keine Web-Oberfläche; die Schnittstellen sind CLI und Python-API.

## Arbeitszyklus für die Fortsetzung

1. Projektzustand lesen: `PROGRESS.md`, `ROADMAP.md`, `ERRORS.md`, `EXPERIMENTS.md`.
2. Tests laufen lassen: `python3 -m unittest discover -s tests`.
3. Benchmark reproduzieren: `python3 -m agentlab benchmark --repeats 3 --seed 20261218 --out benchmarks/results/benchmark.json --md BENCHMARKS.md`.
4. Höchstpriorisierte offene Aufgabe aus `ROADMAP.md` wählen, Hypothese und Metrik vor der Änderung festlegen.
5. Änderung klein halten, Tests ergänzen, Ergebnis messen, in `EXPERIMENTS.md` und `PROGRESS.md` dokumentieren, Git-Zwischenstand erstellen.
