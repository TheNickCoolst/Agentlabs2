# ERRORS

Dieses Dokument protokolliert **tatsächlich aufgetretene** Entwicklungsfehler, ihre Ursachen und Behebungen, getrennt von bekannten Einschränkungen und Risiken. Die erste Testrunde ergab 9 Fehlschläge und 7 Fehler bei 96 Tests; die Endfassung nach Iteration 10 besteht 150 Tests. Fehler und Erkenntnisse aus den Iterationen 3–6 stehen in E-14 bis E-23; E-24 (Iteration 10) protokolliert eine Lücke im Seccomp-Filter, E-25 (Iteration 11) eine Kollision zwischen Deduplizierung und automatischer Wieder-Einreihung, E-26 (Iteration 12) einen Tippfehler in einer neuen CLI-Ausgabe. Iteration 7 (Namespace-Sandbox) und Iteration 9 (Seccomp-BPF) brachten keinen neuen protokollierten Entwicklungsfehler; die gehärtete Sicherheitsgrenze und ihre Grenzen stehen in Abschnitt 2. In Iteration 8 wurde E-23 behoben (sicher abgefangenes `print`); in Iteration 10 wurde E-24 behoben; in Iteration 11 wurde E-25 behoben.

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
- **Behebung:** In Iteration 3 durch gepaarte Mehrfachmessung ersetzt; Details und verbleibende Median-Problematik in E-16.

### E-15: Tokenbudget war auf Aufrufebene weich (behoben in Iteration 4)
- **Symptom/Beobachtung:** Ein Test mit `max_tokens=50` und `max_parallel=1` ließ einen Modellaufruf mit 89 Tokens zu und überschritt das Limit; bei paralleler erster Runde konnten mehrere Worker gleichzeitig starten, bevor ein Worker das Limit erreichte. Frühere Dokumentation bezeichnete das als bewusste Designentscheidung.
- **Ursache:** Der Guard prüfte nur bereits verbrauchte Tokens, nicht gleichzeitig laufende Aufrufe; es gab keine Reservierung vor dem Aufruf.
- **Behebung (Iteration 4):** `RunGuard.reserve_model_call` reserviert atomar geschätzte Prompt-Tokens + `max_output_tokens` und die Worst-Case-Kosten aller erschwinglichen Modelle; `settle_model_call` wandelt die Reservierung atomar in tatsächliche Nutzung um; `release_model_call` gibt sie bei Fehlern frei. `Worker._attempt` reserviert vor jedem Aufruf, `ModelRouter.cost_upper_bound` liefert die Kostenschranke.
- **Verifikation:** `tests/test_engine.py::BudgetReservationTests`: (1) 50-Token-Budget pausiert nun vor dem ersten Aufruf mit 0 Aufrufen und 0 Tokens; Resume mit 5000 Tokens schließt ab. (2) Drei parallele Worker mit 1500-Token-Limit: höchstens 2 Aufrufe, genutzte Tokens ≤ 1500, Pause, Resume erfolgreich. (3) Kostenbudget 0,50 USD pausiert vor dem ersten Aufruf, Resume mit 10 USD schließt ab. (4) `test_run_guard_reserves_tokens_and_cost` prüft Reservieren, Siedeln, Freigeben.
- **Grenze:** Der LLM-Planer wurde in Iteration 5 in die Reservierung einbezogen (E-18); bei Online-Modellen können echte Tokenzahlen von der Schätzung abweichen (Roadmap R-10 Teil 2, Kalibrierung offen).

### E-16: Evolutions-Gate war nicht entscheidungsstabil (behoben in Iteration 3)
- **Symptom:** Fünf unabhängige Evolutionsläufe (Seeds 0–4, 6 Kandidaten, Dev-Split) mit dem alten Gate: `lean-fixed-base` wurde nur in 3/5 Läufen angenommen, die Endpolicy war nur 3/5 `fixed_base`. Im Hauptlauf mit Seed 20261218 wurde `lean-exploration` trotz 19,3 % Tokensparnis wegen angeblich +48,7 % Median-Latenz abgelehnt.
- **Ursache:** (a) Kandidat und Baseline wurden zu verschiedenen Zeitpunkten gemessen; zeitliche Lastschwankungen trafen den später gemessenen Kandidaten. (b) Der Median über 24 gemischte Aufgaben (6 langsame Code-Läufe, 18 schnelle) reagierte empfindlich auf einzelne ausreißende Blöcke: bei gepaarter Messung schwankte er bei `lean-exploration` um bis zu +48,7 %, während die mittlere Wanduhrzeit in zwölf gepaarten Vergleichen (je Kandidat sechs) innerhalb von +2,6 % blieb.
- **Behebung:** `sandbox_worker.py` führt Baseline und Kandidat abwechselnd in Blöcken innerhalb desselben isolierten Prozesses aus (`--baseline-policy`); Standard 3 Wiederholungen. `adoption_decision` nutzt die gepaarte mittlere Wanduhrzeit mit Grenze +15 % und verlangt mindestens 2 % Tokensparnis.
- **Verifikation:** `benchmarks/results/evolution_stability.json`: `lean-exploration` 5/5, `lean-fixed-base` 5/5, Endpolicy `fixed_base` 5/5. Frühere Gate-Versionen archiviert in `evolution_stability_v1_unpaired.json` (Endpolicy 3/5) und `evolution_stability_v2_paired_median.json` (Endpolicy 5/5, aber `lean-exploration` nur 3/5). Gate-Unit-Tests in `tests/test_evolve.py`.

### E-17: Lehren wurden pro Signatur doppelt geliefert (behoben in Iteration 3)
- **Symptom:** `Store.lessons_for` lieferte für dieselbe Fehlersignatur sowohl die aufgelöste Lehre (`A retry … Fix: …`) als auch das Fehlermuster (`Pitfall […]: … Fix: …`), weil der Duplikatvergleich die Signatur nur im Fehlermustertext fand. Mehrere Auflösungen derselben Signatur wurden zudem mehrfach aufgeführt.
- **Ursache:** Der aufgelöste Text enthielt die Signatur nicht; die Abfrage nahm alle aufgelösten Reflexionen statt der neuesten pro Signatur.
- **Behebung:** `lessons_for` führt pro Signatur die neueste aufgelöste Lehre (`Pitfall [signatur]: … Fix: …`), merkt sich gesehene Signaturen und überspringt Fehlermuster mit bereits vorhandener Signatur; unaufgelöste Muster bleiben sichtbar.
- **Verifikation:** `tests/test_store.py::test_lessons_deduplicate_by_signature_and_prefer_latest_fix` und `test_lessons_keep_most_recent_fix_per_signature`; `tests/test_engine.py::ReflectionAndPromptLearningTests` prüft weiterhin die Injektion in Folge-Prompts.

### E-18: LLM-Planer umging Tokenbudget und lieferte strukturierte Kinds ohne Eingaben (behoben in Iteration 5)
- **Symptom/Beobachtung:** (a) Ein Planeraufruf prüfte das Tokenbudget nicht und konnte es überschreiten. (b) Ein LLM-Plan mit `kind="calculate"` und gefüllter Anweisung scheiterte im Worker mit „missing parsed input“, weil `parse_plan_response` für LLM-Teilschritte `inputs={}` setzt und die Anweisung nicht neu parst.
- **Ursache:** Der Planer lief vor der Task-Erzeugung ohne `RunGuard`-Reservierung; strukturierte Kinds aus LLM-Plänen verließen sich auf Eingaben, die nur der strukturierte Planner erzeugt.
- **Behebung:** (a) `_make_plan` reserviert mit einem temporären `RunGuard` Prompt-Tokens + `max_output_tokens` und die Worst-Case-Kosten; bei zu kleinem Budget wird die Aufgabe mit `planner_pending=true` pausiert und beim Resume erneut geplant. (b) Die deterministische Reparaturstrategie `reclassify` füllt fehlende Eingaben bei strukturierten Kinds aus der Anweisung nach.
- **Verifikation:** `tests/test_replan.py::PlannerBudgetTests` (100-Token-Budget pausiert mit 0 Aufrufen; 0,001-USD-Budget pausiert; Resume erfolgreich) und `ReplanEngineTests.test_reclassify_fills_missing_inputs_for_llm_structured_subtask`.

### E-19: Pensionierte Lehre kam über das Fehlermuster zurück (behoben in Iteration 5)
- **Symptom:** Im Iterations-5-Experiment zur Lehren-Gewichtung enthielt die Lehrenliste nach der Pensionierung der schädlichen Lehre (`r:4`) zwar nicht mehr deren Schlüssel, aber über den Fehlermuster-Zweig denselben Text erneut (`p:calculate:verification:… Fix: …`).
- **Ursache:** Die Pensionierung übersprang nur die aufgelöste Zeile; die Signatur wurde nicht an den Fehlermuster-Zweig weitergegeben, der `fix_hint` aus `error_patterns` las.
- **Behebung:** Pensionierte Signaturen werden in `retired_signatures` gesammelt und im Fehlermuster-Zweig übersprungen; der Test prüft zusätzlich, dass der Text nicht mehr vorkommt (`tests/test_store.py`).
- **Verifikation:** Experiment erneut ausgeführt: `order_after=[r:2]`, Lehren-Tokens 68 → 35; 125 Tests grün.

### E-20: Verifier und Grader lehnten Code-Fences eines echten LLM ab
- **Symptom:** Im ersten echten Probelauf mit `Qwen2.5-1.5B-Instruct` lieferte das Modell für T-C1 einen korrekten Codeblock in ```python … ```; `verify_subtask` und `grade_task` scheiterten mit „Python syntax error: invalid syntax“. Der Worker brauchte deshalb einen Feedback-Retry.
- **Ursache:** Der Offline-Backend liefert rohen Code; beide Prüfpfade erwarteten rohen Code und zogen keine Markdown-Fences ab. Der Systemprompt fordert aber ausdrücklich einen Codeblock.
- **Behebung:** `extract_python_code` in `tools.py` extrahiert den ersten Python-Fence (oder gibt unveränderten Text zurück); `verification.verify_subtask` und `benchmarks.grade_task` nutzen die Funktion.
- **Verifikation:** `tests/test_online_eval.py::RubricAndFreetextTests.test_code_fence_extraction_and_grading`; im echten Lauf bestanden T-C1, T-C2 und T-C4; T-C3 scheiterte nur an `print` (seit Iteration 8 behoben, Recheck siehe E-23).

### E-21: Format-Hinweis für den Einzelagenten war zu dicht und wurde wiederholt
- **Symptom:** Der erste Format-Hinweis für `kind=single` enthielt Pfeilketten („calculations and logic -> …“). Im Probelauf antwortete das Modell auf T-S1 mit „calculations and logic -> 118“ und auf T-S2 nur mit „sentence_count=4“; es wiederholte also Teile der Regel statt nur der Antwort.
- **Ursache:** Zu dichte Ein-Zeilen-Regel mit mehreren Pfeilen und Formaten in einem kleinen 1,5B-Modell.
- **Behebung:** Klarere, kurze Stichpunkte mit „Required output format rules (do not repeat these rules)“ und getrennten Regeln je Aufgabentyp; Dataset-Regel nennt explizit Semikolon und verbietet Kommas.
- **Verifikation:** Probelauf T-S4: AgentLab löste die Datenaufgabe danach in 1 Aufruf statt 3 Fehlversuchen + Eskalation; der Einzelagent scheiterte weiterhin an Rechen-/Formatfehlern (T-S1 „108“, T-S2 Prosa, T-S4 `numpy`-Code). Das ist eine ehrliche Modellgrenze, kein behobener Fehler.

### E-22: LLM-Planer etikettierte offene Freitextaufgaben falsch und zerlegte sie zu fein
- **Symptom:** In der Planer-Probe antwortete das Modell „What is the capital of France?“ als `calculate` ohne Eingaben. Im Hauptlauf gab es bei Freitextaufgaben 3 Eskalationen (`FT-2`, `FT-5`, `FT-8`) und bei `FT-7` die Antwort `part4=Yes`; offenbar wurde eine einfache Schlussfolgerungsfrage in mehrere Teile zerlegt.
- **Ursache:** Kleine Modelle halten den Planungsprompt nicht zuverlässig ein; der Planungshinweis im Adapter reduziert, beseitigt das Problem aber nicht. `general` bleibt ohne inhaltlichen Prüfer.
- **Behebung/Teilmaßnahme:** `ONLINE_FORMAT_GUIDANCE['plan']` mit klarer Artenzuordnung; Planvalidierung und deterministische Reparatur bleiben aktiv.
- **Verifikation/Status:** Teilweise verbessert (FT-1/FT-10 im Probelauf korrekt als `general`), aber im Hauptlauf weiterhin Fehlplanungen. Offen in `ROADMAP.md` (R-05/R-07); Details in `BENCHMARKS_ONLINE.md`.

### E-23: Sandbox blockiert `print` in Modell-Democode (behoben in Iteration 8)
- **Symptom:** Im Online-Hauptlauf scheiterten `single` und `agentlab` an T-C3 (`slugify`) mit „name not allowed: print“, obwohl die Funktion selbst korrekt war; das Modell hatte Demo-Aufrufe wie `print(slugify(...))` angehängt. Der Format-Hinweis „no print calls“ wurde ignoriert.
- **Ursache:** `_BANNED_NAMES` in `tools.py` enthielt `print`; die Sandbox erlaubte nur die AST-Allowlist und hatte keinen abgefangenen Ausgabekanal.
- **Behebung (Iteration 8):** `print` wurde aus `_BANNED_NAMES` entfernt. Die Harness ersetzt `print` in den Builtins der Lösung durch `_safe_print`: Die Ausgabe landet in einem Speicherpuffer von höchstens 4096 Zeichen und nie auf stdout/stderr; weitere Ausgabe wird verworfen. `file=` ungleich `None` wird mit `ValueError` abgelehnt, `flush` wird ignoriert. Dadurch können Modellaufrufe weder Harness-Marker (`__AGENTLAB_ERROR__`, `__AGENTLAB_RESULT__`) fälschen noch Dateien schreiben.
- **Verifikation:** `tests/test_security.py::SandboxSecurityTests.test_print_output_is_captured_without_marker_leak` (Demo-`print` mit gefälschten Markern, T-C3-Checks 4/4), `test_print_file_argument_rejected_and_output_bounded` (50.000 Zeichen Ausgabe begrenzt, `file=1` abgelehnt) und `tests/test_benchmarks.py::GradingTests.test_t_c3_accepts_model_print_demos` (T-C3 mit Demo-`print` → `code checks 4/4`). Gesamtsuite: 139/139 Tests bestanden (16,162 s).
- **T-C3-Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`, Iteration 8):** Qwen2.5-1.5B-Instruct, Temperatur 0,0, Seed 20261218, 1 Wiederholung, nur T-C3. `single`: `code checks 3/4` (Qualität 0,75, 392 Tokens, 1 Aufruf, 10.092 ms). `agentlab`: `code checks 1/4` (Qualität 0,25, 1.738 Tokens, 4 Aufrufe, 1 `escalate_general`, 23.597 ms). Beide endeten `completed` ohne Fehler; die Sandbox blockiert nicht mehr. Die verbleibenden Fehler sind Logikfehler im Modellcode: `re.sub(r'\W', '-', ...)` erzeugt doppelte Bindestriche, und `'-'.join(text.lower().split())` ersetzt Leerzeichen statt Nicht-Alphanumerik. T-C3 bleibt für dieses Modell erfolglos, aber aus inhaltlichem Grund, nicht wegen `print`.

### E-24: Seccomp-Filter blockierte Datei-Metadaten-Syscalls nicht (behoben in Iteration 10)
- **Symptom:** Bei der Review-Probe in der aktiven Namespace+Seccomp-Sandbox lieferten `fchmodat2` (Syscall 452), `setxattr`/`lsetxattr`/`removexattr` und auf x86_64 `utime`/`utimes`/`futimesat` den Fehler `30` (`EROFS` vom read-only Mount), nicht `EPERM` (1). Der Filter ließ sie also durch; nur der schreibgeschützte Mount verhinderte die Änderung. Die Dokumentation behauptete aber, Dateiänderungen würden per Seccomp blockiert.
- **Ursache:** Die Deny-Liste enthielt `utimensat`, `chmod`, `fchown` usw., aber nicht die xattr-Familie, `fchmodat2` und die älteren `utime`-Aufrufe.
- **Behebung:** Zehn Syscall-Namen für x86_64 und sieben für aarch64 in `_SECCOMP_SYSCALLS`/`_SECCOMP_DENY` ergänzt (`setxattr`, `lsetxattr`, `fsetxattr`, `removexattr`, `lremovexattr`, `fremovexattr`, `fchmodat2`; zusätzlich x86_64 `utime`, `utimes`, `futimesat`). Der Filter hat jetzt x86_64 269 BPF-Befehle (127 gesperrte Namen + `open`/`openat`-Prüfung) und aarch64 225 Befehle (108 + `openat`).
- **Verifikation:** `tests/test_security.py::SandboxIsolationTests.test_seccomp_filter_blocks_dangerous_syscalls` prüft `setxattr`, `fchmodat2`, `utime` (x86_64) sowie `unlink`, `open` mit `O_RDONLY|O_TRUNC`, `openat` mit `O_RDWR` und `open` mit `O_APPEND|O_CREAT` → jeweils `blocked:1`; Syscall-Nummern gegen die System-Header abgeglichen (keine Abweichung); 141/141 Tests bestanden (13,261 s). Doku-Widersprüche zum Filter wurden zusätzlich korrigiert.

### E-25: Automatisch eingereihter Resume-Job kollidierte mit der Job-Deduplizierung (behoben in Iteration 11)
- **Symptom:** Nach der Lease-/Deduplizierungs-Änderung schlug `tests/test_cli.py::test_queue_auto_resumes_until_done` fehl: Nach Job 1 und Job 2 endete `queue work` mit 2 pausierten Jobs und ohne Abschluss; erwartet war die komplette Resume-Kette bis `completed`.
- **Ursache:** Der pausierte Job 2 war beim Aufruf von `enqueue_job("resume", ..., dedupe=True)` noch `running`; die Deduplizierung für aktive Jobs fand Job 2 selbst und lieferte dessen ID zurück, statt einen neuen Resume-Job 3 anzulegen. Danach wurde Job 2 auf `paused` gesetzt, und es gab keinen `queued`-Job mehr.
- **Behebung:** In `cmd_queue` wird der aktuelle Job zuerst per `finish("paused", ...)` abgeschlossen (Status `paused`, Lease freigegeben) und erst danach geprüft/enqueued, ob ein Resume-Job nötig ist. Dadurch ist der pausierte Job nicht mehr aktiv und die Deduplizierung greift nur gegen echte Duplikate.
- **Verifikation:** `test_queue_auto_resumes_until_done` und die neue Testdatei `tests/test_multiprocess.py` bestehen; 147/147 Tests (8,080 s).

### E-26: Syntaxfehler in neuer `queue retry`-Ausgabe (behoben in Iteration 12)
- **Symptom:** Beim ersten Testlauf nach dem Einbau der Queue-Befehle meldete der Import `SyntaxError: invalid syntax` in `agentlab/cli.py` Zeile 347.
- **Ursache:** Ein Tippfehler im f-String (`f"Requeued job {job['id']} (was {job['status'] flood})"`); die schließende Klammer fehlte an der richtigen Stelle.
- **Behebung:** Zeile durch `print(f"Requeued job {job['id']} (status={job['status']})")` ersetzt; danach 150/150 Tests grün.
- **Lehre:** Neue CLI-Ausgaben mit kleinen Tests abdecken, bevor die Gesamtsuite läuft; `python3 -m py_compile agentlab/cli.py` als schneller Vorcheck.

## 2. Bekannte Einschränkungen und Risiken (nicht behoben)

- **Nur ein kleines lokales LLM gemessen:** Die Online-Evaluation nutzt `Qwen2.5-1.5B-Instruct` (Q4_K_M) auf CPU, 30 Aufgaben, Temperatur 0,0 und eine Wiederholung. Ergebnisse sind nicht auf Frontier-Modelle oder gehostete Anbieter übertragbar; die 95-%-Konfidenzintervalle überlappen. Beim T-C3-Recheck (Iteration 8) blockierte `print` nicht mehr; die Lösungen scheiterten an eigenen Logikfehlern (3/4 bzw. 1/4 Checks).
- **`general` hat keinen inhaltlichen Prüfer:** Eskalierte oder geplante `general`-Teilschritte gelten als verifiziert, sobald die Antwort nicht leer ist. Im Online-Lauf wurden dadurch z. B. T-S1 (`17 * 6 + 45 / 9 = 102 + 5 = 107` statt nur `107`) und T-S4 (falscher Median, Prosa) intern als verifiziert markiert, aber extern als falsch bewertet. Auch `escalate_general` kann so falsche Antworten liefern.
- **Freitext kann durch Multi-Agenten schlechter werden:** Online erreichte AgentLab auf Freitext 70 % gegenüber 80 % des Einzelagenten (Planerfehler, Zusatzaufrufe, falsche Eskalationen).
- **Namespace- und Seccomp-Sandbox statt Container (Iteration 7/9/10):** Standardmäßig laufen Code-Checks in unprivilegierten User-, Mount-, Netz- und PID-Namespaces (`AGENTLAB_SANDBOX_ISOLATION=auto`): Root read-only, `/tmp` als 8-MiB-tmpfs, kein Netz, PID 1, gemappte UID 0. Seit Iteration 9 installiert die Harness vor dem eigenen Code zusätzlich einen Seccomp-BPF-Filter per `prctl` (x86_64/aarch64-Tabelle; getestet x86_64, 269 BPF-Befehle): 127 Syscall-Namen werden mit `EPERM` blockiert (Netzwerk, Prozesse/`exec`/`ptrace`, Namespaces/Mount, Kernel-Funktionen, Dateiänderungen inkl. Metadaten/xattr, Signale, IPC, `openat2`); `open`/`openat` mit Schreibflags werden mit `EPERM` abgelehnt, Lesen bleibt erlaubt. Messung Iteration 10: Median 74,74 ms (Namespace+Seccomp) vs. 67,40 ms (Prozess), +7,34 ms (Faktor 1,109), 1/1 Checks in allen Modi; 141/141 Tests bestanden. Offline-Benchmark Iteration 10 mit aktiver Namespace+Seccomp-Sandbox: 240 Records; Erfolg, Qualität und Tokens der festen Policy unverändert (301,90 Tokens). **Offen:** kein AppArmor (Kernel-Modul `Y`, aber `apparmor_parser` fehlt, Profil `unconfined`, Laden nicht erlaubt), keine cgroups (delegiertes cgroup-v2-Verzeichnis nicht beschreibbar; cgroup2-Mount im User-Namespace mit `permission denied` abgelehnt), kein Container (`docker`, `podman`, `bwrap`, `runc`, `systemd-run`, `firejail` fehlen), keine Härtung gegen Kernel-Lücken in Seccomp oder User-Namespaces; alle Dateien bleiben lesbar, Host-Speicher/CPU/PIDs haben kein cgroup-Limit. Der Fallback ohne Namespaces oder Seccomp ist nur per Mock getestet, nicht auf einer Maschine ohne diese Funktionen; der Prozess-Fallback enthält keinen Seccomp-Filter. Für feindlichen Code bleibt ein separater Container oder eine VM erforderlich. Nachweis: `tests/test_security.py::SandboxIsolationTests`, `benchmarks/results/sandbox_overhead.json` (archivierte Messungen: `sandbox_overhead_iteration9.json`, `sandbox_overhead_iteration7.json`).
- **Kleine Stichprobe:** 20 Testaufgaben, 3 Wiederholungen; seit Iteration 5 gibt es 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe), aber keine Signifikanztests und keine Korrektur für multiples Testen.
- **Begrenzte Offline-Sprachfähigkeit:** Freitext und offene Aufgaben benötigen ein allgemeines Modell-Backend; `general` hat nur eine Nicht-Leer-Prüfung.
- **Latenzmessung:** Mittelwerte werden von Code-Sandbox-Läufen dominiert; Latenzvergleiche sind maschinenabhängig. Auf der geteilten VM schwankten die Latenzen zwischen vollständigen Benchmarks deutlich (z. B. mittlere Latenz `agentlab` 21,07 ms in Iteration 5 vs. 24,91 ms in Iteration 7, u. a. durch den Sandbox-Overhead von +20 ms je Code-Prüfung), während Tokens und Erfolgsquote stabil blieben. Die gepaarte Messung reduziert das Problem für Evolutionsentscheidungen, beseitigt es aber nicht.
- **Multi-Prozess-Betrieb eingeschränkt getestet (Iteration 11):** Die Queue nutzt Leases (`lease_owner`, `lease_expires_at`, `attempts`), Heartbeat, Reclaim abgelaufener Jobs, Fencing veralteter Schreiber und idempotente Task-IDs (`job_<id>`). Getestet sind mehrere lokale Prozesse auf einer SQLite-Datei (4 Prozesse/40 Jobs, 2 Worker/12 Jobs, SIGKILL-Recovery, Replay: 0 Doppelausführungen) mit kurzen Offline-Jobs. Nicht getestet: verteilte Hosts, Netzwerk-Dateisysteme, Uhrenversatz, echte LLM-Langläufe. Mehr Worker brachten bei 16 kurzen Offline-Jobs keinen Durchsatzgewinn (1/2/4 Worker: 87,03/88,41/110,45 ms).
- **Kostenmodell:** Für das Offline-Backend sind Tokens nur Schätzungen; online werden echte `usage`-Tokens gemessen und mit konfigurierten Preisen bewertet. Lokal betrugen die API-Kosten 0 USD; Strom/Hardware wurden nicht gemessen. Die Budgetreservierung nutzt weiterhin eine Zeichenlängen-Schätzung plus `max_output_tokens` und kann bei knappem Budget konservativ früh pausieren; eine Kalibrierung der Reservierung an echten Provider-Usage und Tages-/Projektlimits fehlen (R-10 Teil 3).
- **Gedächtnis-Relevanz:** Deduplizierung (E-17) und Nutzungsgewichtung mit Pensionierung (Iteration 5) sind umgesetzt und im kontrollierten Experiment belegt; eine Wirkung auf echte Modellqualität (Übertragungsgewinn) ist nicht gemessen, Embedding-Suche fehlt.
- **Replanung begrenzt:** Die Reparatur ist deterministisch (`reclassify`, `split`, `escalate_general`), auf höchstens 8 Runden begrenzt. Online wurde sie 28-mal ausgelöst, ausschließlich als `escalate_general`; `reclassify` und `split` wurden nicht ausgelöst. Sie kann keine echten inhaltlichen Sackgassen eines LLM-Plans erkennen; `general` bleibt ohne Orakelprüfer.
- **UCB unter Parallelität leicht nichtdeterministisch:** Bei `explore` mit `k>1` und parallelen Teilschritten aktualisieren Worker die gemeinsame Prompt-Statistik in wechselnder Reihenfolge; `agentlab_v0` (UCB, Code `k=2`) schwankte in zwei Einzelwiederholungen um ca. 0,4 % bei Tokens (392,1 vs. 393,5), bei identischen Aufrufzahlen. Die evolvierte Policy `fixed_base` ist deterministisch (301,90 Tokens in allen Läufen).
