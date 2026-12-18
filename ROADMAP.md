# ROADMAP

Priorisierung nach erwartetem Nutzen und Risiko. Jede Änderung braucht eine vorab festgelegte Metrik, Tests und einen Eintrag in `EXPERIMENTS.md`/`PROGRESS.md`.

## Erledigt (Version 0.1.0, Iterationen 0–4)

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
- [x] 125 automatisierte Tests (Unit, Integration, Sicherheit, Last, CLI, Evolution, Budgetreservierung, Replanung, Planerbudget, Lehrengewichtung)
- [x] Projektgedächtnis, Bericht, Quellcode-Anlage, Git-Zwischenstände

## P0 — Als Nächstes (hoher Nutzen, klare Metrik)

### R-01: Evaluation mit echten LLMs (lokal und optional gehostet)
- **Ziel:** End-to-End-Nachweis mit einem echten Modell über den OpenAI-kompatiblen Adapter, z. B. Ollama mit einem kleinen lokalen Instruct-Modell. In der Entwicklungs-VM war weder Ollama noch ein Modell-Endpunkt verfügbar.
- **Metriken:** Erfolgsquote, Qualität, Tokens (echte Usage-Zahlen), Latenz, Kosten/Erfolg auf einer Teilmenge des Korpus plus neuen Freitextaufgaben; Vergleich Einzelagent vs. AgentLab.
- **Akzeptanz:** reproduzierbarer Bericht `BENCHMARKS_ONLINE.md` mit Modellname/Version, Seed/Temperatur, Rohdaten; keine Offline-Zahlen als Online-Ergebnisse ausgeben.
- **Risiko:** Prompt-Format für strukturierte Arten muss mit echtem Modell geprüft werden; `general` braucht einen geeigneten Prüfmechanismus.

### R-02: Gehärtete Code-Sandbox
- **Ziel:** Ausführung von Modellcode in einem Container/Namespace mit read-only Root, ohne Netzwerk, mit Ressourcenlimits und Seccomp/AppArmor. `unshare` ist auf der VM vorhanden, `docker`, `podman`, `bwrap` nicht; Namespace-Rechte wurden nicht geprüft.
- **Metriken:** Bestehen einer Escape-Test-Suite; Latenz-Overhead; Kompatibilität der Code-Aufgaben.
- **Akzeptanz:** dokumentierte Bedrohungsmodell-Grenzen; Fallback auf aktuelle Prozess-Sandbox, wenn kein Container verfügbar ist.

### R-04: Größerer, leakage-geprüfter Korpus und Statistik (Teil 1 erledigt)
- Erledigt: 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples) in `summarize_records`, `BENCHMARKS.md` und Tests; zeigt die Breite der Tokens (±20 %) und die gesättigte Erfolgsquote.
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
- Offen: hierarchische Replanung mit echtem LLM (Teilresultate bewerten, Hilfsberechnungen einfügen), Replanung über mehrere Teilschritte hinweg, Lernen erfolgreicher Reparaturmuster.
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

- **Zustand:** Code und Tests im Repository; finaler Benchmark in `benchmarks/results/benchmark.json`; archivierte Iterationen `benchmark_iteration1.json` bis `benchmark_iteration3.json`; Stabilitätsläufe `evolution_stability*.json`; Berichte und Gedächtnis im Wurzelverzeichnis.
- **Standard-Home** (`~/.agentlab`) enthält keine für die Fortsetzung nötigen Projektgegenstände; alle Benchmarks nutzten temporäre Verzeichnisse.
- **Starten:** `python3 -m unittest discover -s tests` (125 Tests) und `python3 -m agentlab --help`.
- **Nächster Schritt:** R-01 (echtes Modell) und R-04 (Korpus/Statistik) für Aussagekraft; R-02 vor jedem Einsatz mit nicht vertrauenswürdigem Modellcode; R-06/R-07 für Gedächtnis und Replanung.
- **Bei Zeitlimit:** Dieses Dokument, `PROGRESS.md`, `EXPERIMENTS.md`, `ERRORS.md` und `git log` reichen zur Wiederaufnahme; keine manuellen Zwischenschritte nötig.
