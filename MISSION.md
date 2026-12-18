# MISSION

## Auftrag

AgentLab soll ein ausführbares, zuverlässiges und selbstoptimierendes Multi-Agenten-System sein, das komplexe Aufgaben zerlegt, spezialisierte Agenten dynamisch erzeugt, Lösungswege parallel prüft, Fehler erkennt und behebt, Erfahrungen dauerhaft speichert und seine Ressourcen anhand messbarer Ergebnisse optimiert.

Der aktuelle Stand ist **Version 0.1.0** (18. Dezember 2026). Der Schwerpunkt liegt auf einer belastbaren, deterministischen Orchestrierungsschicht mit austauschbaren Modell-Backends, nicht auf einem bestimmten kommerziellen LLM.

## Leitprinzipien

1. **Erst messen, dann behaupten.** Jede Leistungsaussage muss auf aufgezeichneten Läufen beruhen. Es werden keine Testergebnisse, Quellen oder Messwerte erfunden.
2. **Kontrolle außen, Kreativität innen.** Die äußere Schleife (Planung, Budgets, Zustandsmaschine, Verifikation, Integration) ist deterministisch und prüfbar. Modellaufrufe dürfen stochastisch sein.
3. **Unabhängig verifizieren.** Kein Agent bewertet seine eigene Lösung als korrekt. Jeder Schritt wird mit einem separaten, deterministischen Prüfer oder Sandbox-Test überprüft.
4. **Fehler sind Trainingsdaten.** Fehlschläge werden mit stabilen Signaturen gespeichert; erfolgreiche Korrekturen werden als Lehren in spätere Prompts eingespeist.
5. **Standardmäßig kostenlos und lokal.** Das Standard-Backend ist ein deterministisches Offline-Referenzmodell ohne Netzwerk und ohne API-Schlüssel. Kostenpflichtige Modelle sind opt-in und budgetgesperrt.
6. **Isolation vor Selbstveränderung.** Policy-Verbesserungen laufen in frischen Subprozessen mit bereinigter Umgebung und temporärem Arbeitsverzeichnis. Nur Kandidaten, die den Annahme-Gate bestehen, werden aktiv.
7. **Fortsetzbarkeit ist Teil der Funktion.** Jeder Schritt wird in SQLite gespeichert. Pausierte, unterbrochene oder fehlgeschlagene Aufgaben können ohne Verlust abgeschlossener Teilarbeit fortgesetzt werden.
8. **Ehrliche Grenzen.** Der Benchmark prüft Orchestrierungsmechanik mit einem begrenzten Offline-Modell. Er ist kein Nachweis, dass Multi-Agenten mit Frontier-LLMs grundsätzlich besser sind als Einzelagenten.

## Anforderungen und Umsetzungsstand

| Anforderung | Umsetzung | Nachweis |
|---|---|---|
| Aufgaben analysieren und zerlegen | Deterministischer Planner für strukturierte Aufgaben, Code-Spezifikationen und nummerierte Teile; optionaler LLM-Planner mit strikter JSON- und DAG-Validierung | `agentlab/planner.py`, `tests/test_planner.py`, `tests/test_engine.py` |
| Spezialisierte Agenten dynamisch erstellen | `AgentFactory` erzeugt pro Teilschritt Rolle, Prompt und minimale Tool-Liste | `agentlab/agents.py` |
| Ansätze parallel untersuchen | DAG-parallele Ausführung; Best-of-k-Kandidaten pro Teilschritt mit verschiedenen Prompt-Varianten | `agentlab/engine.py`, `agentlab/agents.py`, `tests/test_engine.py` |
| Ergebnisse vergleichen | Unabhängige Verifikation, Mehrheitsvotum unter verifizierten Kandidaten, deterministische Integration | `agentlab/verification.py`, `Worker._choose_verified` |
| Fehler erkennen und beheben | Verifier-Feedback, begrenzte Wiederholungen, nicht-wiederholbare Fehler stoppen sofort | `FlakyBackend`-Tests, `ERRORS.md` |
| Wissen dauerhaft speichern | SQLite: Aufgaben, Pläne, Versuche, Ereignisse, Reflexionen, Fehlermuster, Wissen, Statistiken, Experimente, Jobs | `agentlab/store.py`, `tests/test_store.py` |
| Aus Fehlern lernen | Fehlersignaturen, Fix-Hinweise, Lehren in Folge-Prompts | `Memory.lessons`, `tests/test_engine.py` |
| Prompts messbar optimieren | UCB1 über vier Prompt-Varianten; Erfolg und Teilpunkte werden pro Rolle/Variante persistiert | `agentlab/prompts.py`, `tests/test_prompts_router.py` |
| Modelle dynamisch auswählen | Router nach geschätzter Qualität, beobachteter Erfolgsquote, Kosten und Latenz; Budgetfilter und Fallback bei temporären Fehlern | `agentlab/router.py`, `tests/test_prompts_router.py` |
| Tokens, Kosten, Zeit minimieren | Budget-Guard, deterministischer Integrator, Kandidatenreduktion durch Evolution, Scope-Optimierung für Worker-Prompts | `BENCHMARKS.md`, `EXPERIMENTS.md` |
| Langfristige Aufgaben, Fortsetzung | Persistente Zustandsmaschine, Step-/Zeit-/Token-/Kosten-/Agentenbudgets, dauerhafte Job-Queue mit automatischer Wieder-Einreihung | `tests/test_engine.py`, `tests/test_cli.py`, `tests/test_load.py` |
| Komponenten isoliert verbessern | Isolierte Policy-Evaluation in Subprozess mit `-I`, bereinigter Umgebung und frischem Home; konservativer Annahme-Gate | `agentlab/evolve.py`, `agentlab/sandbox_worker.py`, `tests/test_evolve.py` |
| Reproduzierbare Benchmarks | 28 Aufgaben mit handgeschriebener Ground Truth, unabhängige Bewertung, feste Seeds, Rohdaten als JSON | `agentlab/corpus.py`, `agentlab/benchmarks.py`, `BENCHMARKS.md` |
| Tests | 100 automatisierte Tests: Unit, Integration, Sicherheit, Last, CLI, Evolution | `python3 -m unittest discover -s tests` |

## Budget- und Sicherheitsregeln

- Standardbackend und alle Tests nutzen ausschließlich lokale, kostenlose Ressourcen. Es wurden keine API-Schlüssel verwendet.
- `max_cost_usd=0` blockiert kostenpflichtige Modelle standardmäßig im Router. Lokale Modelle mit Kosten 0 bleiben erlaubt.
- Token- und Kostenlimits wirken auf Aufrufebene: Ein bereits gestarteter Aufruf wird nicht abgebrochen; danach werden keine neuen Aufrufe begonnen. Gleichzeitige Kandidaten können das Limit daher geringfügig überschreiten.
- Code und Testausdrücke aus Aufgaben werden statisch per AST-Allowlist geprüft und in einem frischen Subprozess mit CPU-, Speicher-, Datei- und Deskriptorlimits ausgeführt. Das ist eine verstärkte Prozessisolation, **kein** Container und kein vollständiger Schutz gegen gezielte Sandbox-Ausbrüche.
- Die Policy-Evolution läuft mit `python -I`, ohne API-Schlüssel in der Umgebung, mit temporärem `HOME`/`TMPDIR` und ausschließlich offline. Sie optimiert Daten (Policy-JSON), keinen beliebigen Code. Ein echter Container-Sandbox ist eine offene Roadmap-Aufgabe.
- Keine Aktion greift auf unautorisierte Systeme zu oder umgeht Sicherheitsbeschränkungen.

## Erfolgskriterien (Stand 18.12.2026)

- Ausführbare CLI und Bibliothek ohne externe Laufzeitabhängigkeiten (Python ≥ 3.10, Standardbibliothek).
- 100 von 100 Tests bestanden (Laufzeit ca. 5,4 s auf der Entwicklungsmaschine).
- Reproduzierbarer Test-Split-Benchmark: AgentLab erreicht 100 % Erfolgsquote gegenüber 50 % des Einzelagenten-Baselines unter demselben Offline-Backend; der Mehraufwand an Tokens beträgt Faktor 3,42 pro Aufgabe, aber nur Faktor 1,71 pro erfolgreicher Lösung.
- Gemessene Verbesserung durch zwei Iterationen: Policy-Evolution senkt die Dev-Tokens um 19,3 %; Scope-Optimierung senkt die Tokens bei 32 Teilen um 73 % (14.787,5 → 3.967,0) bei gleicher Erfolgsquote.
- Vollständige Offenlegung der Grenzen: kein echter LLM-API-Lauf, kleine Stichprobe, keine OS-Container-Isolation, begrenzter Offline-Sprachumfang.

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
