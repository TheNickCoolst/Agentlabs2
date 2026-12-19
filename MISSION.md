# MISSION

## Auftrag

AgentLab soll ein ausführbares, zuverlässiges und selbstoptimierendes Multi-Agenten-System sein, das komplexe Aufgaben zerlegt, spezialisierte Agenten dynamisch erzeugt, Lösungswege parallel prüft, Fehler erkennt und behebt, Erfahrungen dauerhaft speichert und seine Ressourcen anhand messbarer Ergebnisse optimiert.

Der aktuelle Stand ist **Version 0.1.0** (19. Dezember 2026, Iteration 8). Der Schwerpunkt liegt auf einer belastbaren, deterministischen Orchestrierungsschicht mit austauschbaren Modell-Backends. In Iteration 6 wurde AgentLab erstmals mit einem echten lokalen LLM (`Qwen2.5-1.5B-Instruct`, llama.cpp) über den OpenAI-kompatiblen Adapter gemessen. In Iteration 7 wurde die Code-Sandbox um unprivilegierte Namespace-Isolation (read-only Root, kein Netz, PID-Namespace, tmpfs `/tmp`) mit automatischem Fallback gehärtet. In Iteration 8 wurde `print` sicher erlaubt: Die Ausgabe wird in einem begrenzten Speicherpuffer abgefangen und schreibt nie auf stdout/stderr oder in Dateien.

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
| Modelle dynamisch auswählen | Router nach geschätzter Qualität, beobachteter Erfolgsquote, Kosten und Latenz; Budgetfilter, Kostenschranke und Fallback bei temporären Fehlern; Nur-Online-Modus für echte Modellläufe | `agentlab/router.py`, `agentlab/app.py`, `tests/test_prompts_router.py`, `tests/test_online_eval.py` |
| Echte LLM-Evaluation | OpenAI-kompatibler Adapter mit Format-/Planungshinweisen; 20 Korpus-Testaufgaben + 10 neue Freitextaufgaben mit deterministischen Rubrics; echte Usage-Tokens, Latenz und Kosten; `benchmark-online` | `agentlab/online_eval.py`, `agentlab/freetext.py`, `BENCHMARKS_ONLINE.md`, `benchmarks/results/benchmark_online.json` |
| Tokens, Kosten, Zeit minimieren | Budget-Guard mit Reservierung vor jedem Modellaufruf (Worker und LLM-Planer), deterministischer Integrator, Kandidatenreduktion durch Evolution, Scope-Optimierung für Worker-Prompts | `BENCHMARKS.md`, `EXPERIMENTS.md`, `tests/test_engine.py`, `tests/test_replan.py` |
| Langfristige Aufgaben, Fortsetzung | Persistente Zustandsmaschine, Step-/Zeit-/Token-/Kosten-/Agentenbudgets, dauerhafte Job-Queue mit automatischer Wieder-Einreihung | `tests/test_engine.py`, `tests/test_cli.py`, `tests/test_load.py` |
| Komponenten isoliert verbessern | Isolierte Policy-Evaluation in Subprozess mit `-I`, bereinigter Umgebung und frischem Home; gepaarte, abwechselnde Baseline/Kandidat-Blöcke; konservativer Gate | `agentlab/evolve.py`, `agentlab/sandbox_worker.py`, `tests/test_evolve.py` |
| Reproduzierbare Benchmarks | 28 Offline-Aufgaben mit handgeschriebener Ground Truth, 10 neue Freitextaufgaben mit Rubrics, unabhängige Bewertung, feste Seeds, Rohdaten als JSON, 95-%-Bootstrap-Konfidenzintervalle | `agentlab/corpus.py`, `agentlab/freetext.py`, `agentlab/benchmarks.py`, `BENCHMARKS.md`, `BENCHMARKS_ONLINE.md` |
| Sichere Codeausführung | AST-Allowlist; Subprozess mit Ressourcenlimits; Namespace-Isolation über `unshare` (read-only Root, kein Netz, PID-Namespace, 8-MiB-tmpfs `/tmp`), Steuerung `AGENTLAB_SANDBOX_ISOLATION=auto|strict|off`, Fallback auf Prozess-Sandbox; `print` in einen Puffer von höchstens 4096 Zeichen abgefangen (`file=` abgelehnt) | `agentlab/tools.py`, `tests/test_security.py::SandboxIsolationTests`, `tests/test_security.py::SandboxSecurityTests`, `benchmarks/results/sandbox_overhead.json` |
| Tests | 139 automatisierte Tests: Unit, Integration, Sicherheit inkl. Namespace-Sandbox und `print`-Abfang, Last, CLI, Evolution, Budgetreservierung, Replanung, Planerbudget, Lehrengewichtung, Rubric-Grading, Online-Adapter/Online-Modus | `python3 -m unittest discover -s tests` |

## Budget- und Sicherheitsregeln

- Standardbackend, alle Tests und die Online-Evaluation nutzen ausschließlich lokale, kostenlose Ressourcen. Es wurden keine API-Schlüssel verwendet; der lokale Modellserver lief auf `127.0.0.1` und die gemessenen API-Kosten betrugen 0 USD.
- `max_cost_usd=0` blockiert kostenpflichtige Modelle standardmäßig im Router. Lokale Modelle mit Kosten 0 bleiben erlaubt.
- **Reservierung vor Aufruf:** Jeder Worker-Aufruf und jeder optionale LLM-Planeraufruf reserviert atomar `geschätzte Prompt-Tokens + max_output_tokens` sowie die Worst-Case-Kosten aller derzeit erschwinglichen Modelle. Läuft die Reservierung ins Limit, wird die Aufgabe vor dem Aufruf pausiert (beim Planer mit `planner_pending=true` und erneuter Planung beim Resume). Laufende Aufrufe werden nicht abgebrochen. Bei Online-Modellen können echte Tokenzahlen von der Schätzung abweichen, deshalb sollte für harte Kostengrenzen ein Puffer gesetzt werden.
- Code und Testausdrücke aus Aufgaben werden statisch per AST-Allowlist geprüft und in einem frischen Subprozess mit CPU-, Speicher-, Datei- und Deskriptorlimits ausgeführt. Wo unprivilegierte User-Namespaces verfügbar sind (Standard `auto`), läuft die Harness zusätzlich in eigenen User-, Mount-, Netz- und PID-Namespaces: Root ist read-only, `/tmp` ist ein 8-MiB-tmpfs, es gibt keine Netzroute und keinen Zugriff auf Host-Prozesse. Harmloses `print` ist erlaubt, wird aber abgefangen: Die Ausgabe bleibt in einem Puffer von höchstens 4096 Zeichen, erreicht nie stdout/stderr und kann weder Dateien schreiben noch Harness-Marker fälschen; `file=` ungleich `None` wird abgelehnt. Das ist **kein** Container und kein vollständiger Schutz gegen gezielte Sandbox-Ausbrüche (kein Seccomp/AppArmor, keine Kernel-Härtung); ohne Namespaces greift die Prozess-Sandbox.
- Die Policy-Evolution läuft mit `python -I`, ohne API-Schlüssel in der Umgebung, mit temporärem `HOME`/`TMPDIR` und ausschließlich offline. Sie optimiert Daten (Policy-JSON), keinen beliebigen Code. Ein Container-Sandbox ist eine offene Roadmap-Aufgabe.
- Keine Aktion greift auf unautorisierte Systeme zu oder umgeht Sicherheitsbeschränkungen.

## Erfolgskriterien (Stand 19.12.2026, Iteration 8)

- Ausführbare CLI und Bibliothek ohne externe Laufzeitabhängigkeiten (Python ≥ 3.10, Standardbibliothek).
- 139 von 139 Tests bestanden (Laufzeit ca. 16 s auf der Entwicklungsmaschine; enthalten sind drei Evolutionstests mit isolierten Subprozessen, ein Lasttest, Tests für Rubric-Grading und Online-Modus, Escape-, Fallback- und Timeout-Tests der Namespace-Sandbox sowie Tests für abgefangenes `print`, Marker-Schutz, `file=`-Ablehnung und die T-C3-Aufgabe).
- Reproduzierbarer Offline-Test-Split-Benchmark: AgentLab erreicht 100 % Erfolgsquote gegenüber 50 % des Einzelagenten-Baselines unter demselben Offline-Backend; der Mehraufwand an Tokens beträgt Faktor 3,17 pro Aufgabe, aber nur Faktor 1,58 pro erfolgreicher Lösung (301,90 vs. 190,50).
- Reproduzierbare Online-Evaluation mit echtem lokalen LLM (30 Aufgaben = 20 Korpus-Test + 10 Freitext, Temperatur 0,0, Seed 20261218, 1 Wiederholung): `agentlab` 43,3 % Erfolg / Qualität 0,517 / 1.387,2 echte Tokens pro Aufgabe / 17,22 s Wanduhrzeit gegenüber `single` 36,7 % / 0,378 / 284,2 Tokens / 2,57 s; 0 USD API-Kosten. Die Konfidenzintervalle überlappen; auf Freitext war AgentLab schlechter (70 % vs. 80 %). Rohdaten: `benchmarks/results/benchmark_online.json`, Bericht: `BENCHMARKS_ONLINE.md`.
- Gehärtete Code-Sandbox (Iteration 7, R-02): Namespace-Isolation blockiert Schreibzugriff auf `/` (`EROFS`) und Netzwerk (`ENETUNREACH`), erlaubt nur ein 8-MiB-tmpfs `/tmp` und isoliert PIDs; Median-Overhead je Code-Prüfung +20,00 ms (75,36 → 95,36 ms), Offline-Erfolg/Qualität/Tokens unverändert. Rohdaten: `benchmarks/results/sandbox_overhead.json`.
- `print`-Regel geklärt (Iteration 8, E-23): Harmlose `print`-Aufrufe werden in höchstens 4096 Zeichen Puffer abgefangen; gefälschte Marker, `file=` und große Ausgabe sind getestet. T-C3 mit Demo-`print` besteht 4/4; der echte Modell-Recheck ergibt 3/4 (`single`) und 1/4 (`agentlab`) Checks ohne Sandbox-Fehler, die Restfehler sind Modelllogik. Rohdaten: `benchmarks/results/t_c3_recheck.json`.
- Gemessene Verbesserungen (Offline): UCB-Kandidatenreduktion durch Evolution (Dev-Tokens 373,4 → 280,1, −25,0 % in zwei angenommenen Schritten), Scope-Optimierung (32 Teile: 14.787,5 → 3.967,0 Tokens, −73,2 %), gefestigter Annahme-Gate (Endpolicy in 5/5 unabhängigen Evolutionsläufen identisch), Reservierung vor Aufruf (paralleler Test und Planer: keine Budgetüberschreitung), Plan-Reparatur (simuliertes Planerversagen: 0 % → 100 % Erfolg auf 16 Aufgaben), Lehren-Pensionierung (Lehren-Tokens 68 → 35 im kontrollierten Experiment).
- 95-%-Bootstrap-Konfidenzintervalle dokumentieren die Unsicherheit der kleinen Stichprobe: offline `agentlab` Tokens/Aufgabe 239,8–361,6, Erfolgsquote 100 % (gesättigt), `single` 30,0–70,0 %; online `agentlab` Erfolg 26,7–63,3 %, `single` 20,0–53,3 %.
- Vollständige Offenlegung der Grenzen: nur ein kleines lokales Modell mit einer Wiederholung gemessen, `general`-Verifikation nur nicht-leer, Namespace-Sandbox statt Container (kein Seccomp/AppArmor, kein Kernel-Härtungstest), kleine Stichproben, Latenzen maschinenabhängig; der T-C3-Recheck zeigt weiterhin Modelllogikfehler trotz erlaubtem `print`.

## Nicht-Ziele des aktuellen Stands

- Kein allgemeiner Chatbot und kein Ersatz für ein trainierbares LLM.
- Keine automatische Änderung von Python-Quellcode durch das System selbst; die Selbstoptimierung beschränkt sich auf validierte Policies und Prompt-Auswahl.
- Keine Behauptung statistischer Signifikanz bei 20 Offline-Testaufgaben bzw. 30 Online-Aufgaben mit einer Wiederholung.
- Keine Web-Oberfläche; die Schnittstellen sind CLI und Python-API.

## Arbeitszyklus für die Fortsetzung

1. Projektzustand lesen: `PROGRESS.md`, `ROADMAP.md`, `ERRORS.md`, `EXPERIMENTS.md`.
2. Tests laufen lassen: `python3 -m unittest discover -s tests`.
3. Benchmarks reproduzieren: offline `python3 -m agentlab benchmark --repeats 3 --seed 20261218 --out benchmarks/results/benchmark.json --md BENCHMARKS.md`; online mit laufendem lokalem Modellserver `python3 -m agentlab benchmark-online --repeats 1 --seed 20261218 --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md`.
4. Optional Sandbox-Messung: `python3 scripts/measure_sandbox.py` (schreibt `benchmarks/results/sandbox_overhead.json`).
5. Höchstpriorisierte offene Aufgabe aus `ROADMAP.md` wählen, Hypothese und Metrik vor der Änderung festlegen.
6. Änderung klein halten, Tests ergänzen, Ergebnis messen, in `EXPERIMENTS.md` und `PROGRESS.md` dokumentieren, Git-Zwischenstand erstellen.
