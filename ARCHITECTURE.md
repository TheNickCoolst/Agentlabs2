# ARCHITECTURE

## 1. Überblick

AgentLab trennt **Kontrolle**, **Ausführung**, **Verifikation**, **Gedächtnis** und **Optimierung**. Die äußere Schleife ist deterministisch; nur die Worker-Aufrufe an ein Modell-Backend sind potenziell stochastisch.

```text
                         +------------------------------+
       Ziel / Auftrag -->| Planner                      |
                         | strukturiert oder LLM-JSON   |
                         | + DAG- und Schema-Validierung|
                         +--------------+---------------+
                                        | Plan (Teilschritte, Abhängigkeiten)
                                        v
+------------------+        +--------------------+        +----------------------+
| Budget-Guard     |<-------| Engine (DAG-Loop)  |------->| SQLite Store         |
| Tokens/Kosten/   |        | ready-set, Batch,  |        | tasks, subtasks,     |
| Zeit/Agenten     |        | Checkpoint, Pause  |        | attempts, events,    |
+------------------+        +---------+----------+        | memory, stats, jobs  |
                                      |                   +----------------------+
                    +-----------------+------------------+
                    |                 |                  |
                    v                 v                  v
             +-------------+   +-------------+   +----------------+
             | Worker s1   |   | Worker s2   |   | Worker s3 ...  |
             | AgentFactory|   | (parallel)  |   | Best-of-k      |
             | Prompt-Reg. |   |             |   | Verifier-Loop  |
             | ModelRouter |   |             |   | Reflection     |
             +------+------+   +------+------+   +--------+-------+
                    |                 |                   |
                    +-----------------+-------------------+
                                      v
                         +------------------------------+
                         | Verifier + Sandbox           |
                         | unabhängige Neuberechnung    |
                         +--------------+---------------+
                                        | verified results
                                        v
                         +------------------------------+
                         | Deterministischer Integrator |
                         | part1=... | part2=...        |
                         +--------------+---------------+
                                        v
                         +------------------------------+
                         | Finaler Checkpoint + Episode |
                         | + Queue-Fortsetzung          |
                         +------------------------------+
```

## 2. Module

| Modul | Verantwortung |
|---|---|
| `agentlab/types.py` | Datenklassen, Fehlertypen, Validierung von Policy und Budget |
| `agentlab/budget.py` | Thread-sicherer `RunGuard` für Token-, Kosten-, Zeit- und Agentenlimits |
| `agentlab/store.py` | SQLite-Schema und Zugriffe, Transaktionen, WAL, Job-Queue, Experimente |
| `agentlab/memory.py` | Fehlersignaturen, Reflexionen, Lehren, Wissensspeicher, Episoden |
| `agentlab/prompts.py` | Rollenprompts, vier Varianten, UCB1-Auswahl, Prompt-Zusammenbau |
| `agentlab/models.py` | Offline-Referenzbackend, OpenAI-kompatibler HTTP-Adapter mit Format-/Planungshinweisen je Aufgabentyp, Token-Schätzung |
| `agentlab/router.py` | Modellauswahl nach Qualität, beobachtetem Erfolg, Kosten, Latenz; Fallback |
| `agentlab/tools.py` | sicherer Rechner, Textstatistik, Texttransformation, Datensatzmetriken, Logik, Code-Sandbox (AST-Allowlist, Prozess- und Namespace-Isolation, Seccomp-BPF), Code-Fence-Extraktion, Code-Rezepte |
| `agentlab/planner.py` | strukturierte Zerlegung, Code-Checks, LLM-Plan-Parsing, Planvalidierung, deterministische Plan-Reparatur, Komposition |
| `agentlab/verification.py` | unabhängige Prüfer je Teilschrittart |
| `agentlab/agents.py` | `AgentFactory`, `Worker` mit Kandidaten, Feedback-Retries, Reflexion, Votum |
| `agentlab/engine.py` | DAG-Ausführung, Planung, Batch-Steuerung, Pause/Resume, Abschluss |
| `agentlab/app.py` | Fassade `AgentLab`, Home-Verwaltung, Router-Aufbau aus Umgebungsvariablen, Nur-Online-Modus |
| `agentlab/corpus.py` | 28 Benchmark-Aufgaben mit handgeschriebener Ground Truth (Dev/Test), optionales Rubric-Feld |
| `agentlab/freetext.py` | 10 neue Freitextaufgaben mit deterministischen Rubric-Checks (R-01) |
| `agentlab/benchmarks.py` | Bewertung inkl. Rubric-Grading und Code-Fence-Extraktion, Einzelagenten-Baseline (offline/online), Systemläufe, Kennzahlen, Skalierbarkeit |
| `agentlab/online_eval.py` | echte LLM-Evaluation mit OpenAI-kompatiblem Endpunkt, Nur-Online-Umgebung, Server-Metadaten, Gesamtbericht |
| `agentlab/evolve.py` | Kandidatenbibliothek, isolierte Subprozess-Evaluation, Annahme-Gate, Hill-Climbing |
| `agentlab/sandbox_worker.py` | vertrauenswürdiger Kindprozess für die isolierte Policy-Evaluation |
| `agentlab/reporting.py` | automatische Erzeugung von `BENCHMARKS.md` und `BENCHMARKS_ONLINE.md` aus Rohdaten |
| `agentlab/cli.py` | Kommandozeile für Run, Resume, Status, Trace, Wissen, Gedächtnis, Queue, Evolution, Benchmark, Online-Benchmark, Stress, Policy |

## 3. Planung und Aufgabenzerlegung

### 3.1 Strukturierter Planner

`plan_structured(goal)` erkennt drei Fälle:

1. **Code-Spezifikation:** `def name(...)` plus Python/Funktion plus optionaler `Checks:`-Block. Es entsteht ein `code`-Teilschritt mit Funktionsname und Testausdrücken.
2. **Nummerierte Multi-Part-Aufgabe:** sequenzielle Teile `(1)`, `(2)`, … werden anhand ihrer Präfixe klassifiziert: `Calculate:`, `Analyze the text:`, `Transform the text: … Operation:`, `Data: … Compute:`, `Logic: Next number…`, `Logic: Evaluate the boolean expression…`. Jeder Teil wird ein unabhängiger Teilschritt; ein `synthesize`-Knoten hängt von allen Teilen ab.
3. **Einzelaufgabe:** genau ein Teilschritt. Nicht erkannte Freitextaufgaben werden `general` und benötigen ein allgemeines Modell-Backend.

Eingaben werden strukturiert geparst (`expression`, `text`, `operations`, `values`, `metrics`, `mode`, `spec`, `assignments`), damit Tools und Verifier unabhängig vom Modell rechnen können.

### 3.2 Optionaler LLM-Planner

Bei `planner=llm` oder `auto` mit allgemeinem Backend und nicht strukturiert erkannter Aufgabe erzeugt ein allgemeines Modell einen JSON-Plan. Dieser wird als **untrusted input** behandelt:

- JSON-Extraktion auch aus Code-Fences;
- maximal `max_plan_subtasks` Teilschritte (Standard 12 für LLM-Pläne);
- erlaubte Arten nur `calculate, text_stats, text_transform, dataset, logic, code, general`;
- ID-Bereinigung, Duplikatbehandlung, Entfernung von Selbstabhängigkeiten;
- unbekannte Abhängigkeiten, Zyklen, zu lange Instruktionen und unerreichbare Knoten führen zu `PlanValidationError`;
- Blätter erhalten eindeutige `part_label`s; der Integrator wird immer vom System ergänzt, nie vom Modell;
- bei ungültigem Plan fällt die Engine auf den strukturierten Plan zurück und protokolliert das Ereignis `planner_result` mit `ok=false`.

### 3.3 Validierung

`validate_plan` prüft:
- 1..128 Teilschritte (strukturiert), gültige Arten und IDs, existierende Abhängigkeiten, keine Selbstabhängigkeit;
- Zyklen explizit per Kahn-Toposortierung (nicht nur Erreichbarkeit);
- Erreichbarkeit aller Teilschritte vom Root.

Ein während der Entwicklung gefundener Fehler: Die erste Fassung prüfte nur Erreichbarkeit und akzeptierte dadurch Zyklen, die vom Root aus erreichbar waren. Der Test `test_plan_validation_errors` deckte das auf; die Prüfung wurde um eine explizite Toposortierung ergänzt (`ERRORS.md`, E-01).

### 3.4 Deterministische Plan-Reparatur

Scheitert ein Teilschritt endgültig (nach `max_attempts`), versucht die Engine vor dem Aufgabenabbruch eine Plan-Reparatur (`repair_plan`). Die Runden sind durch `max_replans` begrenzt (0..8, Standard 2); jede Strategie wird pro Teilschritt höchstens einmal versucht. Die Reihenfolge ist fest:

1. **`reclassify`:** Die Anweisung wird mit `parse_instruction` neu geparst. Erkennt der Parser eine strukturierte Art, wird der Teilschritt umklassifiziert (z. B. `general` → `calculate`) und fehlende Eingaben werden aus der Anweisung gefüllt (LLM-Pläne liefern `inputs={}`).
2. **`split`:** Hat ein Teilschritt ohne `part_label` eine nummerierte Liste als Anweisung, wird er in strukturierte Teilschritte plus deterministischen Integrator zerlegt; abhängige Knoten und ggf. der Root werden umgehängt.
3. **`escalate_general`:** Ist ein allgemeines Modell-Backend konfiguriert, wird ein gescheiterter strukturierter Teilschritt als `general` erneut versucht.

Jede Reparatur wird per `Store.sync_plan` transaktional gespeichert (neue Spezifikationen, neue Teilschritte, Entfernen ersetzter Knoten, Zurücksetzen auf `pending`) und als Ereignis `plan_repaired` mit Runde, Strategie und Details protokolliert. Beim Resume zählt die Engine bereits verwendete Reparaturen aus den Ereignissen. Der Benchmark-/Experimentnachweis nutzt einen simulierten Planer, der alles als `general` etikettiert.

## 4. Dynamische Agenten und Ausführung

### 4.1 AgentFactory

Pro Teilschritt wird eine Spezifikation mit Rolle, Systemprompt und minimaler Tool-Liste erzeugt:

| Art | Rolle | Tools | Verifikation |
|---|---|---|---|
| `calculate` | Quantitative Analyst | `calculator` | unabhängige Neuberechnung mit `safe_calc` |
| `text_stats` | Text Analyst | `text_stats` | Neuberechnung der Wort-/Satz-/Längstwortstatistik |
| `text_transform` | Text Transformer | `text_transform` | Neuberechnung der Operationskette |
| `dataset` | Data Analyst | `dataset` | Neuberechnung aller angeforderten Metriken |
| `logic` | Logical Reasoner | `logic` | Neuberechnung von Sequenz oder Bool-Ausdruck |
| `code` | Software Engineer | `python_sandbox` | AST-Prüfung + isolierte Check-Ausführung |
| `synthesize` | Integrator | – | deterministische Komposition, Formatprüfung |
| `general` | Generalist | – | nur nicht-leere Antwort (kein deterministischer Orakelprüfer) |

### 4.2 Worker-Schleife

1. Kandidatenzahl `k = policy.explore.get(kind, 1)` in der ersten Runde, danach 1.
2. Prompt-Varianten werden per UCB1 (oder `fixed_base`) gewählt; bei `k > 1` werden unterschiedliche Varianten bevorzugt und die Kandidaten in einem Thread-Pool parallel aufgerufen.
3. Jeder Kandidat erhält eine deterministische Seed-Ableitung aus Task-ID, Teilschritt-ID und Kandidatenindex.
4. Jeder Kandidat wird **sofort unabhängig verifiziert**. Erfolg und Teilpunkte werden pro Rolle/Variante und Modell/Rolle gespeichert.
5. Sind verifizierte Kandidaten vorhanden, gewinnt die Mehrheit gleicher Antworten; bei Gleichstand der zuerst gelistete. Es werden nur verifizierte Kandidaten zugelassen.
6. Scheitern alle Kandidaten, wird eine Fehlersignatur gespeichert, das Verifier-Feedback in die nächste Runde übernommen und um bekannte Lehren ergänzt. Nicht-wiederholbare Backendfehler beenden die Schleife sofort.
7. Für die in einer Runde injizierten Lehren wird nach der Runde verbucht, ob sie zu einem verifizierten Ergebnis führten (`lesson_stats`). Die nächste Runde lädt die dann aktuell gerankten Lehren.
8. Nach `max_attempts` erfolgt ein endgültiger Teilschrittfehler; die Engine versucht dann eine Plan-Reparatur (Abschnitt 3.4). Ist keine Strategie mehr möglich oder ist `max_replans` erreicht, endet die Aufgabe als `failed`; bereits abgeschlossene Geschwister bleiben gespeichert.

Der Integrator ist absichtlich **deterministisch** und verbraucht keine Modell-Tokens. Ergebnisse werden als `part1=… | part2=…` zusammengesetzt.

### 4.3 DAG-Steuerung und Nebenläufigkeit

Die Engine bestimmt in jeder Runde alle `pending`-Teilschritte, deren Abhängigkeiten `done` sind. Die Batch-Größe ist begrenzt durch `max_parallel`, verbleibende Schritt-Slots (`max_steps`) und freie Agenten-Slots (`max_agents`). Ein `ThreadPoolExecutor` führt den Batch aus; Ergebnisse werden einzeln und thread-sicher in SQLite gespeichert. Danach wird erneut ausgewertet.

Wichtige Grenzen:
- SQLite wird mit WAL, `busy_timeout` und einem prozessinternen `RLock` genutzt. Die Job-Queue ist zusätzlich für mehrere Prozesse auf derselben Datenbank abgesichert: atomare Job-Übernahme per `BEGIN IMMEDIATE`, zeitliche Leases, Heartbeat, Reclaim abgelaufener Leases und Fencing veralteter Schreiber (Abschnitt 7). Die Aufgaben-Engine selbst ist weiterhin für einen schreibenden Prozess je Aufgabe ausgelegt.
- Der Guard reserviert Agenten vor dem Start eines Batches und speichert die Nutzung. Bei einem harten Absturz können verbrauchte Tokens eines laufenden Aufrufs verloren gehen; abgeschlossene Versuche werden beim Resume aus der `attempts`-Tabelle rekonstruiert.
- Vor jedem Worker- und jedem LLM-Planeraufruf reserviert der Guard atomar geschätzte Prompt-Tokens plus `max_output_tokens` sowie die Worst-Case-Kosten aller derzeit erschwinglichen Modelle. Liegt die Reservierung über dem Restbudget, wird die Aufgabe vor dem Aufruf pausiert. Nach Erfolg wird die Reservierung atomar in tatsächliche Nutzung umgewandelt, bei Fehlern freigegeben. Laufende Aufrufe werden nicht abgebrochen. Kann das Budget den Planer nicht decken, bleibt die Aufgabe mit `planner_pending=true` pausiert und plant beim Resume mit erhöhtem Budget erneut.
- Fehlgeschlagene Teilschritte werden am Schleifenanfang behandelt: zuerst Reparaturversuch (Abschnitt 3.4), sonst Aufgabenabbruch.

## 5. Verifikation, Tools und Sandbox

### 5.1 Deterministische Verifier

- `calculate`: AST-basierter Rechner ohne `eval`, erlaubt nur Zahlen, `+ - * / // % **`, Klammern und `sqrt, abs, round, min, max, pi, e`; Limits für Länge, Knotenzahl, Tiefe, Exponent und Ergebnisgröße.
- `text_*`: Wortregex `[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*`, Satztrennung an `.!?`, längstes Wort mit Erstfund-Tie-Break; Operationen `lower, upper, strip, reverse_words, sort_words, slug` (`slug` ist ASCII-strikt).
- `dataset`: Summe, Mittelwert, Median, Spannweite, Min, Max, Anzahl; Ausgabe in angeforderter Reihenfolge mit 10 Nachkommastellen (gekürzt).
- `logic`: Sequenzfortsetzung für arithmetische, geometrische und quadratische Folgen; boolescher Ausdruck mit Präzedenz `NOT > AND > OR` per rekursivem Parser.
- `code`: AST-Allowlist (keine Klassen, keine privaten Attribute/Zugriffe, keine `format`-Methoden, nur freigegebene Importe, keine verbotenen Builtins; harmloses `print` ist erlaubt und wird abgefangen) plus Subprozess mit `-I -S`, bereinigtem Environment, CPU-Zeitlimit, 256 MiB Adressraum, 1 MiB Dateilimit und 16 Dateideskriptoren. Testausdrücke werden ebenfalls AST-geprüft und mit einer eingeschränkten Builtin-Menge ausgewertet. In Iteration 7 kam eine Namespace-Schicht und in Iteration 9 ein Seccomp-BPF-Filter hinzu (unten).

### 5.2 Namespace- und Seccomp-Isolation und Grenzen der Sandbox (Bedrohungsmodell)

Die Code-Sandbox kombiniert vier Schichten:

1. **Statische AST-Allowlist:** blockiert Imports außerhalb der Allowlist, `eval/exec/open`, Dunder- und private Attribute, `format`/`format_map`, Klassen und verbotene Namen (`print` ist erlaubt und wird von der Harness abgefangen, siehe unten).
2. **Ressourcenlimits im Subprozess:** `python -I -S`, bereinigtes Environment (`PATH`, `PYTHONIOENCODING`, `PYTHONHASHSEED`), CPU-Zeitlimit, 256 MiB Adressraum, 1 MiB Dateilimit, 16 Dateideskriptoren, Timeout mit `SIGKILL` für die gesamte Prozessgruppe (auch im Namespace-Modus), eingeschränkte Builtin-Menge für Checks.
3. **Namespace-Isolation (nur im Modus `namespace`, Iteration 7):** `unshare --user --mount --net --pid --fork --map-root-user`; danach Root im Mount-Namespace read-only remountet, `/tmp` als 8-MiB-tmpfs, leere Netz-Namespace ohne Route, eigener PID-Namespace (Harness ist PID 1), gemappte UID 0 innerhalb des User-Namespaces (entspricht dem unprivilegierten Host-Benutzer), Harness wird per stdin übergeben.
4. **Seccomp-BPF-Filter (nur im Modus `namespace`, Iteration 9, erweitert in Iteration 10):** Die Harness installiert vor dem eigenen Code per `prctl(PR_SET_NO_NEW_PRIVS, 1)` und `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ...)` einen Filter (x86_64: 269 BPF-Befehle, 127 gesperrte Syscall-Namen; aarch64: 225 Befehle, 108; getestet nur x86_64) und prüft `PR_GET_SECCOMP == 2`. Falsche Architektur und x32 ABI werden beendet. Für die gesperrten Syscall-Namen liefert der Filter `EPERM` (Fehler 1): Netzwerk-Sockets, Prozess-Erzeugung/`exec`, `ptrace`/`process_vm_*`, Namespaces/Mount, Kernel-Funktionen (Module, Reboot, `bpf`, `perf_event_open`, Keyring, `io_uring`), Datei-Löschen/Umbenennen/Rechte und Metadaten (`chmod`/`chown`, xattr-Familie, `utimensat`, `fchmodat2`, x86_64 `utime`/`utimes`/`futimesat`), `memfd_create`, Signale, SysV-IPC, `inotify`/`fanotify` und `openat2`. Zusätzlich lässt er `open`/`openat` nur ohne Schreibflags zu (`O_WRONLY|O_RDWR|O_CREAT|O_TRUNC|O_APPEND`, Maske `0x643`); Lesen bleibt erlaubt, damit Python erlaubte Module importieren kann.

`print` schreibt nie auf stdout/stderr: Die Harness ersetzt es in den Builtins der Lösung durch `_safe_print`. Dieses sammelt höchstens 4096 Zeichen in einem Speicherpuffer und verwirft weitere Ausgabe, lehnt `file=` ungleich `None` ab und ignoriert `flush`. So können Modell-Demoaufrufe die Harness-Marker `__AGENTLAB_ERROR__`/`__AGENTLAB_RESULT__` nicht fälschen und keine Dateien schreiben; die Speicher- und Zeitlimits bleiben aktiv.

Steuerung über `AGENTLAB_SANDBOX_ISOLATION`: `auto` (Standard: Namespace+Seccomp, sonst Prozess-Sandbox), `strict` (verweigert die Codeausführung mit `namespace sandbox is required but unavailable`, wenn Namespaces oder Seccomp fehlen), `off` (nur Prozess-Sandbox). Der Namespace-Probe läuft einmal pro Prozess und prüft die Namespace-Kette (read-only Root, tmpfs, Schreibrechte); der Seccomp-Probe installiert den Filter einmal in einem kurzen Kindprozess. Auf Architekturen ohne Syscall-Tabelle (unterstützt: x86_64 und aarch64; getestet: x86_64) oder ohne `prctl`-Seccomp fällt `auto` auf die Prozess-Sandbox zurück; `strict` verweigert.

**Nachweis (Iteration 10, R-02):** Escape-Tests (`tests/test_security.py::SandboxIsolationTests`) prüfen die Namespace-Schicht allein (`seccomp=False`): read-only Root (`EROFS`, 30), fehlende Netzroute (`ENETUNREACH`, 101), beschreibbares `/tmp`, gemappte UID 0, PID 1; und die volle Sandbox: `Seccomp: 2`, `Seccomp_filters: 1`, Socket/Fork/Exec/Datei-Schreibzugriff auf `/tmp` sowie `open` mit `O_RDONLY|O_TRUNC`, `openat` mit `O_RDWR`, `open` mit `O_APPEND|O_CREAT`, `unlink`, `setxattr`, `fchmodat2`, `utime` (x86_64) → `EPERM` (1), Lesen erlaubt. Dazu Timeout-Abbruch, Fallback und Strict-Modus; `test_auto_falls_back_when_seccomp_unavailable` prüft den Fallback ohne Seccomp per Mock. `SandboxSecurityTests` prüfen zusätzlich abgefangenes `print` (auch mit gefälschten Markern), die Ablehnung von `file=` und die Begrenzung großer Ausgabe. Messung `benchmarks/results/sandbox_overhead.json` (Skript `scripts/measure_sandbox.py`, Iteration 10): Median 67,40 ms (Prozess) vs. 74,74 ms (Namespace+Seccomp) je Code-Prüfung, +7,34 ms (Faktor 1,109); Mittel 67,40 vs. 74,83 ms (+7,43 ms); Strict-Modus Median 75,03 ms (gleicher Pfad, Differenz ist Rauschen). Kompatibilität 1/1 in `off`, `auto`, `strict`; Gesamtsuite 141/141 Tests (13,261 s). Archivierte Messungen: Iteration 9 `sandbox_overhead_iteration9.json` (62,60 → 75,76 ms, +13,16 ms; 117 Namen, 249 Befehle), Iteration 7 `sandbox_overhead_iteration7.json` (75,36 → 95,36 ms, +20,00 ms). Der Offline-Benchmark mit aktiver Namespace+Seccomp-Sandbox (Iteration 10, 240 Records, `benchmarks/results/benchmark.json`) bestätigt Erfolg, Qualität und Tokens der festen Policy (301,90 Tokens/Aufgabe; Latenz `agentlab` 18,31 ms Mittel / 3,65 ms Median, Code 79,83 ms; Latenz maschinenabhängig). Der T-C3-Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`) zeigt: `print` blockiert nicht mehr, aber die Modelllösungen scheitern weiter an eigenen Logikfehlern (3/4 bzw. 1/4 Checks).

**Nicht abgedeckt (gemessen in Iteration 9/10):** kein AppArmor-Profil (Kernel-Modul aktiv `Y`, aber kein `apparmor_parser`, Profil `unconfined`; Laden erfordert Rechte), keine cgroups (cgroup v2 ist eingehängt, das eigene delegierte Verzeichnis `/freebuff/bf7df2327b0d6c551b520f81` ist aber nicht beschreibbar; `mount -t cgroup2` im User-Namespace scheitert mit `permission denied`), kein Container (`docker`, `podman`, `bwrap`, `runc`, `systemd-run`, `firejail` fehlen). Der Seccomp-Filter prüft keine Pfade, sondern nur Syscall-Nummern und die Schreibflags von `open`/`openat`; alle Dateien bleiben lesbar. `prctl` ist nicht gesperrt (zusätzliche Filter können nur strenger machen). Es gibt keine Härtung gegen Kernel-Lücken in Seccomp oder User-Namespaces. `/tmp` ist auf 8 MiB begrenzt, aber Host-Speicher, CPU-Zeit und Prozesszahl haben kein cgroup-Limit; die RLIMITs (CPU, 256 MiB Adressraum, 1 MiB Datei, 16 Deskriptoren) bleiben aktiv. Auf Systemen ohne Namespaces oder Seccomp greift in `auto` die Prozess-Sandbox (dort ohne Namespace-Schutz und ohne Seccomp-Filter); `strict` verweigert. Für feindlichen Code bleibt ein separater Container oder eine VM erforderlich. Das Offline-Backend führt nur bekannte, geprüfte Rezepte aus. `print` ist nur ein abgefangener Ausgabekanal und öffnet keinen Datei- oder Netzwerkzugriff.

### 5.3 Verifikationsgrenze bei `general`

Für freie Aufgaben gibt es keinen deterministischen Orakelprüfer. Der Verifier akzeptiert nur nicht-leere Antworten. Das ist eine bewusste Einschränkung; ein LLM-Richter würde eine neue, selbst wieder fehleranfällige Komponente einführen. Der Benchmark enthält deshalb keine freien `general`-Aufgaben.

## 6. Gedächtnis und Persistenz

SQLite-Datei `agentlab.db` im Home-Verzeichnis (Standard `~/.agentlab`, überschreibbar mit `--home` oder `AGENTLAB_HOME`).

| Tabelle | Inhalt |
|---|---|
| `meta` | aktive Policy und Konfiguration |
| `tasks` | Ziel, Status, Plan-JSON, Konfiguration, Antwort, Fehler, Nutzung, Zeitstempel |
| `subtasks` | Spezifikation, Status (`pending/done/failed/running`), Ergebnis |
| `attempts` | jeder Modellaufruf inkl. Rolle, Modell, Variante, Tokens, Kosten, Latenz, Verifikationsergebnis, Fehler |
| `events` | append-only Ereignisprotokoll für Audit und Trace |
| `error_patterns` | Fehlersignatur, Art, Häufigkeit, Beispiel, Fix-Hinweis |
| `reflections` | konkrete Fehlschläge und erfolgreiche Korrekturen |
| `lesson_stats` | Injektionen und erfolgreiche Folgeversuche je Lehre (`r:<reflection_id>` oder `p:<signatur>`) |
| `prompt_stats` | Trials, Erfolge, Reward-Summe pro Rolle/Variante |
| `model_stats` | Trials, Erfolge, Kosten, Latenz pro Modell/Rolle |
| `knowledge` | semantische und episodische Einträge mit Quelle, Konfidenz, Nutzung |
| `experiments` | Kandidaten-Policy, Basis, Metriken, Annahme, Begründung |
| `jobs` | dauerhafte Queue (`run`/`resume`) mit Status, Fehler, Lease (`lease_owner`, `lease_expires_at`) und `attempts` |

Fehlersignaturen normalisieren Zahlen und kürzen Text, z. B. `calculate:verification:<sha1[:8]>`. Dadurch werden gleichartige Fehler zusammengeführt. Erfolgreiche Retries setzen einen Fix-Hinweis und erzeugen eine aufgelöste Reflexion. `lessons_for(kind)` liefert höchstens drei kompakte Lehren für spätere Prompts: pro Fehlersignatur die neueste aufgelöste Lehre, danach unaufgelöste Fehlermuster ohne bereits vorhandene Signatur. Jede Zeile enthält die Signatur (`Pitfall [<signatur>]: …`), sodass keine Doppelungen entstehen.

Seit Iteration 5 werden aufgelöste Lehren nach gemessenem Nutzen sortiert: `lesson_stats` zählt Injektionen und erfolgreiche Folgeversuche; die Rangfolge nutzt den Laplace-Wert `(Erfolge + 1) / (Injektionen + 2)` und bei Gleichstand die Aktualität. Lehren mit mindestens drei Injektionen und einer Erfolgsquote unter 20 % werden pensioniert und auch im Fehlermuster-Zweig übersprungen. Der Prompt sieht dadurch nur noch bewährte oder neue Lehren.

## 7. Fortsetzbarkeit und Langläufer

- **Statusmaschine:** `running → completed | failed | paused`. `resume` ist für `paused`, `failed` und liegengebliebene `running`-Aufgaben zulässig; abgeschlossene Aufgaben werden unverändert zurückgegeben.
- **Pause-Gründe:** Step-Slice (`max_steps`), Zeit-Slice (`max_seconds`), Tokenbudget, Kostenbudget, Agentenbudget, Planerbudget (`planner_pending`). Der Zeit-Slice gilt pro Aufruf; Token-, Kosten- und Agentenlimits sind kumulativ über die Aufgabe.
- **Resume:** lädt Budget und Policy aus der Aufgabe (nicht die aktuelle globale Policy), rekonstruiert die Nutzung aus `attempts`, setzt `running`/`failed`-Teilschritte auf `pending`, lässt `done` unangetastet und setzt die DAG-Schleife fort. Abgeschlossene Teilschritte werden nie erneut ausgeführt. Bei `planner_pending` wird zuerst mit dem erhöhten Budget neu geplant und der Plan per `sync_plan` ausgetauscht.
- **Queue:** `queue add --goal ...` oder `--resume-task ...`; `queue work --limit N [--lease-seconds 120]` arbeitet Jobs ab. Pausiert ein Job nur wegen Step- oder Zeit-Slice, wird automatisch ein Resume-Job eingereiht (Duplikate verhindern `has_queued_resume` und atomares `dedupe=True`). Budgetbedingte Pausen werden nicht automatisch wiederholt, damit keine Endlosschleife ohne Budgeterhöhung entsteht. Seit Iteration 11 erzeugt `queue work` eine Worker-ID und übernimmt Jobs per `claim_next_job`: Die Übernahme ist durch `BEGIN IMMEDIATE` exklusiv, `attempts` wird erhöht, und ein Hintergrund-Heartbeat (`_JobLease`) verlängert die Lease während der Arbeit. Ein per Absturz (`SIGKILL`) beendeter Worker verliert seinen Job nach Ablauf der Lease; `recover_expired_jobs`/die nächste Übernahme reiht ihn wieder als `queued` ein. `update_job(..., owner=worker)` weist veraltete Schreiber ab. `run`-Jobs nutzen die deterministische Task-ID `job_<id>`: Bei einem Replay nach Crash wird eine vorhandene Aufgabe fortgesetzt oder als `done` vermerkt, statt doppelt ausgeführt zu werden. `queue add` ist für aktive gleiche Ziele idempotent (`dedupe=True`).
- **Trace:** `agentlab trace <id>` zeigt Ereignisse und alle Modellversuche.

## 8. Modell-Router und Prompt-Optimierung

### 8.1 Router

Jeder Eintrag hat ein `ModelProfile` (Qualität, Prompt-/Completion-Kosten pro 1k Tokens, geschätzte Latenz, lokal ja/nein, allgemein tauglich ja/nein). Die Auswahl:

1. Filter: `requires_general` verlangt `general_purpose`; kostenpflichtige Modelle werden bei `remaining_cost <= 0` oder zu geringem Restbudget ausgeschlossen.
2. Geschätzte Qualität: Laplace-geglättet `(Erfolge + 2·Prior) / (Trials + 2)` aus `model_stats` für die Rolle.
3. Score: `Qualität − λ_Kosten·geschätzte Kosten − λ_Latenz·Latenz`.
4. Absteigend sortiert; bei temporären Fehlern wird der nächste Kandidat versucht, bei nicht-wiederholbaren Fehlern sofort abgebrochen.

Standardmäßig ist nur `offline-v1` registriert. Über `AGENTLAB_BASE_URL`, `AGENTLAB_MODEL` und optionale Variablen wird ein OpenAI-kompatibler Endpunkt (z. B. lokales Ollama oder llama.cpp) ergänzt. Kostenlose lokale Endpunkte sind erlaubt; kostenpflichtige Modelle benötigen ein explizites Kostenbudget. Für die ehrliche Online-Evaluation kann `include_offline=False` (bzw. `build_router(..., include_offline=False)`) den Offline-Fallback vollständig entfernen, damit ausschließlich das echte Modell antwortet.

Der OpenAI-Adapter ergänzt für echte Modelle knappe Formatregeln je Aufgabentyp (z. B. nur eine Zahl bei `calculate`, `key=value`-Paare mit Semikolon bei `text_stats`/`dataset`, ein Python-Codeblock bei `code`) und einen Planungshinweis, der offene Aufgaben als `general` einordnet. Diese Hinweise verändern das Offline-Backend und die Offline-Benchmarkzahlen nicht. Markdown-Code-Fences aus Modellantworten werden vor Syntaxprüfung, Sandbox und Bewertung entfernt (`extract_python_code`).

### 8.2 Prompt-Optimierung

Vier Varianten: `base`, `strict`, `stepwise`, `concise`; ergänzt um rollenspezifische Basisanweisungen und Tool-Hinweise. UCB1 wählt Varianten anhand beobachteter Rewards (1,0 bei Erfolg, Teilpunkte bei Code). `fixed_base` wählt immer `base`. Ein Kandidat aus der Evolution schaltet auf `fixed_base`, um die kürzesten Prompts zu verwenden.

Wichtig: Auf dem deterministischen Offline-Backend ändert der Prompttext nicht die Rechenlogik. Gemessene Tokenunterschiede zwischen Varianten entstehen durch unterschiedliche Promptlängen. Die UCB-Lernfähigkeit wird mit einem skriptgesteuerten Backend getestet (`test_ucb_explores_then_exploits_best`, `test_parallel_candidates_are_compared_and_verified_one_is_selected`). Mit echten stochastischen LLMs muss die Prompt-Optimierung neu gemessen werden.

## 9. Isolierte Selbstoptimierung

`agentlab evolve` (bzw. `run_evolution`) startet für jede Kandidaten-Policy einen frischen Python-Prozess:

```text
python -I agentlab/sandbox_worker.py --project-root … --policy candidate.json \
       --baseline-policy active.json --split dev --seed … --repeats 3 --result result.json
```

Mit `--baseline-policy` evaluiert der Worker Baseline und Kandidat abwechselnd in Blöcken (`Kandidat, Baseline` bei geradem Block, umgekehrt bei ungeradem Block) mit jeweils frischem temporären Home. Dadurch sind Latenzvergleiche gepaart und weniger empfindlich gegen zeitliche Lastschwankungen.

- `-I` ignoriert `PYTHONPATH` und Benutzer-Site-Pakete.
- Environment enthält nur `PATH`, `HOME`, `TMPDIR`, `PYTHONIOENCODING`, `AGENTLAB_ISOLATED`; keine API-Schlüssel.
- Arbeitsverzeichnis, `HOME`, `TMPDIR` und Ergebnisdateien liegen in einem temporären Verzeichnis.
- Der Worker importiert ausschließlich das Projekt und nutzt `offline_only=True`.
- Die Kandidaten-Policy wird im Eltern- und Kindprozess gegen ein striktes Schema validiert (nur `explore` und `prompt_strategy`, Wertebereiche).
- Isolation ist Prozess-/Umgebungsisolation, **kein** Container. Ein bösartiger Kandidat kann nicht als Code eingeschleust werden, weil nur Daten akzeptiert werden; das Projekt selbst wird als vertrauenswürdig vorausgesetzt.

### Annahme-Gate

Ein Kandidat wird nur übernommen, wenn:
- Erfolgsquote und mittlere Qualität nicht sinken;
- bei Qualitätsgewinn die Tokens pro Aufgabe höchstens um 25 % steigen und die mittlere Latenz höchstens um 25 % zunimmt;
- bei gleicher Qualität mindestens 2 % Tokens eingespart werden und die mittlere Wanduhrzeit pro Aufgabe höchstens 15 % schlechter ist als die der gepaarten Baseline.

Kandidatenbibliothek: `lean-exploration` (`explore={}`), `deep-code-exploration` (`code=3`), `broad-two-way`, `fixed-base-prompts`, `lean-fixed-base`, `deep-code-four`. Standard sind 3 Wiederholungen pro Kandidat. Die Gate-Metrik ist die gepaarte mittlere Latenz; der Median erwies sich bei der ms-skalierten Mischlast als instabil (bei `lean-exploration` bis +48,7 % zwischen gepaarten Läufen) und wird nur berichtet. Stabilitätsnachweis: `benchmarks/results/evolution_stability.json` (Endpolicy in 5/5 Läufen identisch).

## 10. Benchmark- und Bewertungsarchitektur

- **Korpus:** 28 Aufgaben: 14 `multi_part` (4 Dev, 10 Test), 8 `single_part` (2 Dev, 6 Test), 6 `code` (2 Dev, 4 Test). Ground Truth ist handgeschrieben, nicht aus den Tools generiert.
- **Bewertung:** Zahlen mit Toleranz `1e-6`; Metrikstrings als Key-Value-Dictionaries unabhängig von der Reihenfolge; Texttransformationen exakt; Code über isolierte Checks mit Teilpunkten. `success` verlangt volle Punktzahl.
- **Einzelagent:** ein Prompt, ein Aufruf an dasselbe Offline-Backend, kein Planner, keine Verifikation, kein Retry, keine Tools. Mehrteilige Aufgaben werden vom Offline-Backend ehrlich als nicht einpassfähig abgelehnt.
- **Systeme:** `single`, `agentlab_v0` (Anfangspolicy `explore.code=2`), `agentlab` (evolvierte Policy, im finalen Lauf `explore={}`, `fixed_base`), `agentlab_serial` (`max_parallel=1`). Jeder Lauf nutzt frische temporäre Homes; drei Wiederholungen mit Seed `20261218`. Evolution nutzt den Dev-Split mit 3 Wiederholungen pro Kandidat und gepaarter Baseline.
- **Kennzahlen:** Erfolgsquote, mittlere Qualität, Tokens/Aufgabe, Tokens/Erfolg, Fehlerquote, Latenz (Mittel/Median), CPU-Zeit, Modell-/Tool-Aufrufe, Agenten, `pass^k`, Konsistenz über Wiederholungen, Kategorien; 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples, fester Seed) für Erfolg, Tokens und Qualität.
- **Skalierbarkeit:** synthetische Aufgaben mit 2, 4, 8, 16, 32 unabhängigen Rechen-Teilschritten, Parallelbreiten 1, 4, 8, zwei Wiederholungen.
- **Online-Evaluation (R-01):** `agentlab benchmark-online` nutzt denselben Bewertungsansatz, aber einen echten OpenAI-kompatiblen Endpunkt, nur das echte Modell (`include_offline=False`), die 20 gehaltenen Korpus-Testaufgaben plus 10 neue Freitextaufgaben (`freetext.py`) mit deterministischen Rubric-Checks. Gemessen werden echte `usage`-Tokens, Wanduhr- und Backend-Latenz, Modellaufrufe, Fehlerquote und Kosten aus konfigurierten Preisen (lokal 0 USD). Der Einzelagent erhält denselben Format-Hinweis wie die Worker; AgentLab nutzt die stabile Offline-Policy `explore={}`, `fixed_base` und `planner=auto`. Ergebnisse und Fehleranalyse stehen ausschließlich in `BENCHMARKS_ONLINE.md` und `benchmarks/results/benchmark_online.json`, getrennt von den Offline-Zahlen.
- **Grenzen:** Tokens sind für das Offline-Backend aus Zeichenlängen geschätzt (online echte Usage-Werte); Latenzen sind maschinenabhängig; die Stichproben sind klein; das Offline-Backend ist kein allgemeines LLM; die Online-Messung nutzt ein kleines quantisiertes CPU-Modell mit einer Wiederholung und ist nicht statistisch signifikant.

## 11. Verworfene oder zurückgestellte Alternativen

| Alternative | Entscheidung | Grund |
|---|---|---|
| Freier Mehrparteien-Chat zwischen Agenten | verworfen | teuer, schwer auditierbar, Fehlerpropagation; stattdessen expliziter DAG und strukturierte Artefakte |
| LLM-as-Judge als alleiniger Verifier | zurückgestellt | korrelierte Fehler und Sycophancy-Risiko; deterministische Verifier bevorzugt |
| Vollständige Code-Selbstmodifikation | zurückgestellt | ohne OS-Container zu riskant; stattdessen isolierte Policy-Evolution |
| Vektor-/Embedding-Gedächtnis | zurückgestellt | zusätzliche Abhängigkeit; aktuell lexikalische Suche und Fehlersignaturen ausreichend |
| Unbegrenzte Retries | verworfen | Kostenexplosion, Endlosschleifen; harte Obergrenze 8, Standard 3 |
| LLM für die Endintegration | verworfen | Formatdrift und Zusatzkosten; deterministischer Integrator |
| Sofortige Parallelexploration für alle Arten | verworfen | gemessen hoher Token-Mehrverbrauch ohne Genauigkeitsgewinn im Offline-Regime; per Policy steuerbar |
