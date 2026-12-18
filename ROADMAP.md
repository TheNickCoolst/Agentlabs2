# ROADMAP

Priorisierung nach erwartetem Nutzen und Risiko. Jede Änderung braucht eine vorab festgelegte Metrik, Tests und einen Eintrag in `EXPERIMENTS.md`/`PROGRESS.md`.

## Erledigt (Version 0.1.0)

- [x] Recherche und Schwachstellenanalyse existierender Multi-Agenten-Systeme (`KNOWLEDGE.md`)
- [x] Deterministischer Planner, optionaler LLM-Planner mit Schema-/DAG-Validierung
- [x] Dynamische AgentFactory, paralleler DAG, Best-of-k-Kandidaten, Mehrheitsvotum
- [x] Unabhängige Verifier für Rechnen, Text, Datensatz, Logik, Code-Sandbox, Integration
- [x] SQLite-Gedächtnis: Tasks, Subtasks, Attempts, Events, Fehlermuster, Reflexionen, Wissen, Statistiken, Experimente, Jobs
- [x] Retry mit Verifier-Feedback, Fehlersignaturen, Lehren in Folge-Prompts
- [x] Budget-Guard für Tokens, Kosten, Zeit, Agenten, Schritte
- [x] Pause/Resume, Crash-Recovery, dauerhafte Queue mit automatischer Wieder-Einreihung
- [x] Modell-Router mit Budgetfilter, beobachteter Qualität und Fallback; OpenAI-kompatibler Adapter
- [x] UCB1-Prompt-Optimierung, feste Basisvariante
- [x] Isolierte Policy-Evolution mit Annahme-Gate
- [x] 28-Aufgaben-Korpus, Einzelagenten-Baseline, 240-Record-Benchmark, Skalierbarkeitstest
- [x] Prompt-Scoping (Iteration 2): −23 % Tokens bei Multi-Part, −73 % bei 32 Teilen
- [x] 100 automatisierte Tests (Unit, Integration, Sicherheit, Last, CLI, Evolution)
- [x] Projektgedächtnis, Bericht, Quellcode-Anlage, Git-Zwischenstände

## P0 — Als Nächstes (hoher Nutzen, klare Metrik)

### R-01: Evaluation mit echten LLMs (lokal und optional gehostet)
- **Ziel:** End-to-End-Nachweis mit einem echten Modell über den OpenAI-kompatiblen Adapter, z. B. Ollama mit einem kleinen lokalen Instruct-Modell.
- **Metriken:** Erfolgsquote, Qualität, Tokens (echte Usage-Zahlen), Latenz, Kosten/Erfolg auf einer Teilmenge des Korpus plus neuen Freitextaufgaben; Vergleich Einzelagent vs. AgentLab.
- **Akzeptanz:** reproduzierbarer Bericht `BENCHMARKS_ONLINE.md` mit Modellname/Version, Seed/Temperatur, Rohdaten; keine Offline-Zahlen als Online-Ergebnisse ausgeben.
- **Risiko:** Prompt-Format für strukturierte Arten muss mit echtem Modell geprüft werden; `general` braucht einen geeigneten Prüfmechanismus.

### R-02: Gehärtete Code-Sandbox
- **Ziel:** Ausführung von Modellcode in einem Container/Namespace mit read-only Root, ohne Netzwerk, mit Ressourcenlimits und Seccomp/AppArmor.
- **Metriken:** Bestehen einer Escape-Test-Suite; Latenz-Overhead; Kompatibilität der Code-Aufgaben.
- **Akzeptanz:** dokumentierte Bedrohungsmodell-Grenzen; Fallback auf aktuelle Prozess-Sandbox, wenn kein Container verfügbar ist.

### R-03: Stabiler Evolutions-Gate
- **Ziel:** Entscheidungen nicht auf eine einzelne laute Latenzmessung stützen.
- **Umsetzung:** mindestens 3 Wiederholungen pro Kandidat auf Dev; Median-Latenz und Token-Median; Akzeptanz nur bei Token-Reduktion ≥ 2 % ohne Latenzverschlechterung > 15 % im Median; optional Bootstrap-Konfidenz.
- **Metriken:** Entscheidungsstabilität von `lean-fixed-base` über 5 unabhängige Evolutionsläufe; Laufzeit.
- **Akzeptanz:** reproduzierbare Entscheidung über 5 Läufe, dokumentiert in `EXPERIMENTS.md`.

### R-04: Größerer, leakage-geprüfter Korpus und Statistik
- **Ziel:** Mindestens 100 Aufgaben, davon ein signifikanter Anteil unbeobachteter Testfälle; externe Aufgaben (z. B. SWE-bench-Lite-Teilmenge, GAIA-Teilmenge) nur mit sauberer Lizenz und reproduzierbarer Umgebung.
- **Metriken:** Konfidenzintervalle, Bootstrap, Varianz über ≥ 5 Seeds; Fehleranalyse nach Kategorien.
- **Akzeptanz:** vorab festgelegter Auswertungsplan; keine nachträgliche Testauswahl.

## P1 — Wichtige Verbesserungen

### R-05: Prompt-Optimierung mit stochastischen Modellen
- Größere Variantenbibliothek (z. B. rollenspezifische Few-Shot-Beispiele, Formatvorlagen), UCB vs. Thompson-Sampling vs. feste Baseline auf echtem LLM vergleichen.
- **Metrik:** Qualitätsgewinn auf gehaltenem Test-Split bei gleichem Tokenbudget; Overfitting-Kontrolle durch frischen Test-Split.
- **Akzeptanz:** messbarer Vorteil oder dokumentierte Nullhypothese; UCB wird nicht als „besser“ bezeichnet, wenn nur Promptlänge gemessen wurde.

### R-06: Gedächtnis verdichten und Relevanz bewerten
- `lessons_for` deduplizieren; Reflexionen nach Nützlichkeit (erfolgreiche Folge-Retries) gewichten; veraltete Lehren abwerten; optional Embedding-Suche als optionale Abhängigkeit.
- **Metrik:** Übertragungsgewinn auf neuen Fehlerklassen; Prompt-Token-Overhead; Anzahl falsch injizierter Lehren.
- **Akzeptanz:** kontrolliertes Experiment mit/ohne Lehren; keine Verschlechterung der Erfolgsquote.

### R-07: Hierarchische Planung und Replanung
- Planner, der Teilresultate bewertet und bei wiederholtem Fehlschlag den Plan anpasst (Teilaufgabe ersetzen, vereinfachen, Hilfsberechnung einfügen), mit harter Begrenzung der Replanungsrunden.
- **Metrik:** Erfolgsquote bei Aufgaben, die initial fehlschlagen; Zusatzkosten; Endlosschleifen-Schutz.
- **Akzeptanz:** Replanung nur bei nachweisbarem Nutzen; DAG- und Budget-Invarianten bleiben getestet.

### R-08: Multi-Prozess-Betrieb und Idempotenz
- Worker-Leases, Heartbeats, Wiederaufnahme verwaister Leases; idempotente Tool-Seiteneffekte; optional PostgreSQL/Redis nur falls nötig.
- **Metrik:** Crash-Tests mit `SIGKILL`, Doppelausführung von Seiteneffekten = 0; Durchsatz.
- **Akzeptanz:** Lasttest mit mehreren Prozessen auf derselben DB.

### R-09: Dauerbetriebs-Dienst
- `agentlab daemon` mit Queue-Worker, geplanter Policy-Evolution, Berichtsrotation und sauberem Shutdown; Betrieb über Tage mit Checkpoints.
- **Metrik:** 24-h-Soak-Test, Speicherleck, abgeschlossene Jobs, Wiederaufnahme nach Neustart.
- **Akzeptanz:** reproduzierbarer Soak-Test mit Protokoll.

### R-10: Präzise Budgetreservierung und Kostenmodell
- Token-Schätzung vor dem Aufruf reservieren; Überschreitung durch Parallelität verhindern; echte Provider-Usage kalibrieren; harte Kostenlimits pro Tag/Projekt.
- **Metrik:** Maximale Budgetüberschreitung = 0; Schätzfehler gegenüber echter Usage.
- **Akzeptanz:** Test mit parallelen Aufrufen und knappem Budget.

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

## Checkpoint-Anweisungen

- **Zustand:** Code und Tests im Repository; finaler Benchmark in `benchmarks/results/benchmark.json`; Iteration-1-Archiv in `benchmarks/results/benchmark_iteration1.json`; Berichte und Gedächtnis im Wurzelverzeichnis.
- **Standard-Home** (`~/.agentlab`) enthält keine für die Fortsetzung nötigen Projektgegenstände; alle Benchmarks nutzten temporäre Verzeichnisse.
- **Starten:** `python3 -m unittest discover -s tests` und `python3 -m agentlab --help`.
- **Nächster Schritt:** R-03 (Gate-Stabilität) oder R-01 (echtes Modell), je nach verfügbarer Umgebung; R-02 vor jedem Einsatz mit nicht vertrauenswürdigem Modellcode.
- **Bei Zeitlimit:** Dieses Dokument, `PROGRESS.md`, `EXPERIMENTS.md`, `ERRORS.md` und `git log` reichen zur Wiederaufnahme; keine manuellen Zwischenschritte nötig.
