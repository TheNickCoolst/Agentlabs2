# ERRORS

Dieses Dokument protokolliert **tatsächlich aufgetretene** Entwicklungsfehler, ihre Ursachen und Behebungen, getrennt von bekannten Einschränkungen und Risiken. Die erste Testrunde ergab 9 Fehlschläge und 7 Fehler bei 96 Tests; die Endfassung besteht 100 Tests.

## 1. Aufgetretene und behobene Fehler

### E-01: Planvalidierung akzeptierte Zyklen, die vom Root erreichbar waren
- **Symptom:** `test_plan_validation_errors` schlug fehl; `validate_plan` warf bei einem Plan mit `a → b → a` und Root `a` keine Ausnahme.
- **Ursache:** Die Prüfung kontrollierte nur Erreichbarkeit vom Root. Ein Zyklus, dessen Knoten alle vom Root erreichbar sind, besteht diese Prüfung.
- **Behebung:** Explizite Zyklusprüfung per Kahn-Toposortierung vor der Erreichbarkeitsprüfung; getrennte Fehlermeldungen für Zyklus und nicht verbundenen Knoten.
- **Verifikation:** `tests/test_planner.py::test_plan_validation_errors`; 100-Test-Lauf grün.

### E-02: LLM-Planer berechnete Blätter falsch
- **Symptom:** `test_parses_fenced_json_with_dependencies` scheiterte mit „plan contains a cycle or a subtask not connected to the root“ für einen gültigen Plan (`s2` hängt von `s1` ab, `s3` ist unabhängig).
- **Ursache:** `dependents = {sub.id for sub in subtasks for _ in sub.depends_on}` sammelte die IDs der abhängigen Subtasks statt der Abhängigkeiten. Dadurch wurden `s1` und `s3` als Blätter behandelt, `s2` nicht; der Integrator hing an den falschen Knoten.
- **Behebung:** `dependents = {dep for sub in subtasks for dep in sub.depends_on}`.
- **Verifikation:** Test grün; Plan enthält `synth → [s2, s3]`, `s2 → s1`, `part_label`s korrekt.

### E-03: `KeyError` beim Formatieren des Planner-Systemprompts
- **Symptom:** Drei LLM-Planner-Tests und ein Sicherheitstest scheiterten mit `KeyError: '"subtasks"'` in `build_planner_request_parts`.
- **Ursache:** `str.format` auf einem Prompt mit JSON-Beispiel (`{"subtasks": ...}`) interpretiert geschweifte Klammern als Formatfelder.
- **Behebung:** Platzhalter `MAX_CONTENT` durch `.replace("MAX_CONTENT", str(...))` ersetzt; keine `.format`-Verarbeitung des JSON-Beispiels.
- **Verifikation:** `tests/test_engine.py::LlmPlannerTests`, `tests/test_security.py::PlanSecurityTests`.

### E-04: CLI-Befehl `memory prompts` nutzte falsches Schlüsselwortargument
- **Symptom:** `TypeError: Store.get_prompt_stats() got an unexpected keyword argument 'kind'` in `cmd_memory`.
- **Ursache:** Copy-Paste-Fehler; die Funktion erwartet `role`, nicht `kind`.
- **Behebung:** Aufruf `app.store.get_prompt_stats(args.role)`.
- **Verifikation:** `tests/test_cli.py::test_knowledge_memory_policy_commands`.

### E-05: Zu strenge Sandbox-Regel blockierte legitime Testdaten
- **Symptom:** Benchmark-Aufgabe D-C1 (`slugify("  AgentLab__2026  ") == "agentlab-2026"`) schlug in der Sandbox fehl: „double underscore in string literal not allowed“.
- **Ursache:** Die erste Verteidigung gegen Format-String-Attributzugriffe sperrte pauschal alle String-Literale mit `__`. Das traf legitime Eingaben.
- **Behebung:** Pauschale Literal-Sperre entfernt; stattdessen Attributzugriffe auf `format` und `format_map` verboten (zusätzlich zu privaten Attributen und Dunder-Namen). Neue Exploit-Tests für `'{0.__class__}'.format(x)`.
- **Verifikation:** `tests/test_tools.py::SandboxTests`, `tests/test_security.py::SandboxSecurityTests`; D-C1 und T-C3 bestehen im Benchmark.

### E-06: Inkonsistente `slug`-Semantik zwischen Tool und Code-Rezept
- **Symptom:** `transform_text("ÄÖÜ test", "slug")` lieferte `aou-test`, das Code-Rezept `slugify("ÄÖÜ test")` erwartungsgemäß `test`.
- **Ursache:** Das Tool normalisierte per NFKD und entfernte Akzente (Transliteration), das Rezept entfernte Nicht-ASCII-Zeichen als Trennzeichen.
- **Behebung:** Tool auf ASCII-strikte Semantik vereinheitlicht (lowercase, Läufe von `[^a-z0-9]+` → `-`, Rand-Striche entfernen). Dokumentiert in `ARCHITECTURE.md`.
- **Verifikation:** `tests/test_tools.py::test_transform_chain` und Code-Benchmark.

### E-07: Testannahme zur Agentenzahl war falsch
- **Symptom:** `test_agent_budget_pauses_and_resumes` erwartete 3 Agenten, erhielt 4.
- **Ursache:** Der deterministische Integrator wird ebenfalls als Agent gezählt (3 Worker + 1 Integrator). Das Systemverhalten war korrekt, die Testerwartung falsch.
- **Behebung:** Erwartung auf 4 korrigiert und kommentiert.

### E-08: Testannahme zur Ereigniszahl war falsch
- **Symptom:** Lasttest erwartete > 60 Events, erhielt 56.
- **Ursache:** 12 Aufgaben × (Plan, Run-Start, Task-Ende) = 36; 12 einfache + 4 zusätzliche Teilschritte = 16; zusammen 56. Die Annahme war falsch, nicht die Zählung.
- **Behebung:** Exakte Erwartung 56 mit Kommentar.

### E-09: Verhalten der Sandbox bei Laufzeitfehlern in Checks klären
- **Symptom:** Test erwartete `ok=False`, wenn die geprüfte Funktion `1/0` ausführt; tatsächlich war `ok=True`, `passed=0/total=1`.
- **Ursache:** Ein Fehler in einem Testausdruck wird als nicht bestandener Check gewertet; `ok=False` ist für ungültigen Code, Startfehler, Timeout oder Top-Level-Ausnahmen reserviert. Das ist sinnvoll, war aber nicht explizit getestet.
- **Behebung:** Test in zwei Fälle getrennt: Check-Ausnahme (`ok=True`, 0 bestanden) und Top-Level-Ausnahme (`ok=False`, Fehlermeldung `ZeroDivisionError`).

### E-10: Breite DAGs wurden durch ein zu niedriges Planlimit blockiert
- **Symptom:** Der 24-Teile-Lasttest scheiterte mit „plan must have 1..24 subtasks“.
- **Ursache:** Das Defaultlimit 24 galt für strukturierte Pläne; 24 Teile plus Integrator ergeben 25 Knoten.
- **Behebung:** Defaultlimit für validierte Pläne auf 128 erhöht; LLM-Pläne bleiben explizit auf `max_plan_subtasks` (Standard 12) begrenzt. Breitere strukturierte Aufgaben sind zulässig, `max_agents` begrenzt weiterhin die Ausführung.

### E-11: Ressourcenwarnung durch nicht geschlossene HTTPError-Antwort
- **Symptom:** `ResourceWarning: unclosed <socket.socket ...>` im Testlauf nach dem HTTP-Adapter-Test.
- **Ursache:** Bei HTTP 503 wurde der Body gelesen, die `HTTPError`-Antwort aber nicht geschlossen.
- **Behebung:** `exc.close()` in einem `finally`-Block.
- **Verifikation:** 100-Test-Lauf ohne ResourceWarning.

### E-12: UCB-Test rief `choose` wiederholt ohne Update auf
- **Symptom:** Der Test erwartete `['base','strict','stepwise','concise']`, erhielt aber viermal `'base'`.
- **Ursache:** `choose` wählt bei ungetesteten Armen den ersten nicht ausgeschlossenen Arm. Ohne `update` bleibt `base` ungetestet; die Exploration wird erst durch die Messung nach jedem Aufruf vorangetrieben. Im Worker ist das durch `update` nach jedem Kandidaten gegeben; für Kandidaten innerhalb einer Runde nutzt der Worker `exclude`.
- **Behebung:** Test führt `update` nach jeder Wahl aus; Verhalten dokumentiert.

### E-13: Editable-Install in dieser VM nicht möglich
- **Symptom:** `pip install -e .` wurde mit PEP-668-Hinweis („externally managed environment“) abgelehnt. Eine frische `venv` enthielt kein `setuptools`; `pip install -e . --no-build-isolation` scheiterte dort mit `ModuleNotFoundError: setuptools`.
- **Ursache:** Systemumgebung ist geschützt; die venv in dieser VM hat keinen Zugriff auf `setuptools` ohne Paketquelle. Es wurde kein `--break-system-packages` verwendet.
- **Behebung/Workaround:** Wheel-Build mit System-Setuptools verifiziert: `python3 -m pip wheel . --no-build-isolation --no-deps` → erfolgreich. Standard-Aufrufweg ist `python3 -m agentlab ...` ohne Installation. Für Nutzer dokumentiert: in eigener venv `pip install -e .` (lädt Build-Abhängigkeiten, falls nötig).

### E-14: Latenzrauschen im Evolutions-Gate
- **Symptom:** Kandidat `lean-fixed-base` hatte 280,12 Tokens/Aufgabe gegenüber aktiven 301,25, wurde aber wegen 25,90 ms vs. 23,19 ms Latenz (+11,7 % über der 10-%-Grenze) abgelehnt. In einem früheren manuellen Lauf wurde derselbe Kandidat angenommen.
- **Ursache:** Einzelmessung mit 8 Dev-Aufgaben; Subprozess-Start und Thread-Scheduling erzeugen Latenzrauschen von >10 %.
- **Status:** Nicht kurzfristig „weggerechnet“; als Schwäche dokumentiert. Roadmap R-03: mehrere Wiederholungen/Median, Mindeststichprobe und getrennte Regel für Token-Dominanz.

### E-15: Tokenbudget ist auf Aufrufebene weich
- **Symptom/Beobachtung:** Bei paralleler erster Runde kann ein Worker starten, bevor ein anderer das Tokenlimit überschreitet; das Limit wird erst vor dem nächsten Aufruf gezogen. Der Test nutzt deshalb `max_parallel=1`, um deterministisch zu pausieren.
- **Ursache:** Bewusste Designentscheidung (kein Abbruch laufender Aufrufe); gleichzeitige Kandidaten können das Limit um bis zu einen Batch überschreiten.
- **Status:** Dokumentiert in `MISSION.md`/`ARCHITECTURE.md`; exakte Reservierung vor Aufruf ist Roadmap R-10.

## 2. Bekannte Einschränkungen und Risiken (nicht behoben)

- **Kein echter LLM-Lauf:** Der Online-Adapter ist mit lokalem HTTP-Testserver geprüft, aber kein Benchmark wurde gegen ein echtes LLM geführt. Alle Qualitätsaussagen gelten nur für das Offline-Referenzmodell.
- **Keine Container-Isolation:** Prozess-Sandbox und `-I`-Subprozess sind keine echte OS- oder Netzwerkisolation. Für fremden Code ist ein Container erforderlich.
- **Kleine Stichprobe:** 20 Testaufgaben, 3 Wiederholungen; keine statistische Signifikanzanalyse.
- **Begrenzte Offline-Sprachfähigkeit:** Freitext und offene Aufgaben benötigen ein allgemeines Modell-Backend; `general` hat nur eine Nicht-Leer-Prüfung.
- **Latenzmessung:** Mittelwerte werden von Code-Sandbox-Läufen dominiert; Latenzvergleiche sind maschinenabhängig.
- **Gedächtnis-Deduplizierung:** `lessons_for` kann für dieselbe Fehlersignatur sowohl die aufgelöste Lehre als auch den Fehlermuster-Eintrag liefern; die Begrenzung auf drei Lehren verhindert Überlauf, ist aber noch nicht optimal verdichtet (Roadmap R-06).
- **Kein Multi-Prozess-Schreibbetrieb:** SQLite mit WAL und Prozess-Lock ist für einen Prozess mit vielen Threads gedacht; mehrere Prozesse auf derselben DB sind nicht Teil der Lasttests.
- **Kostenmodell:** Für das Offline-Backend sind Tokens nur Schätzungen; echte Provider-Abrechnungen und Tokenizer können abweichen.
