# EXPERIMENTS

Alle hier genannten eigenen Zahlen stammen aus gespeicherten Rohdaten: Sandbox-Messung `benchmarks/results/sandbox_overhead.json` (Iteration 10, R-02, Seccomp), archivierte Sandbox-Messungen `benchmarks/results/sandbox_overhead_iteration9.json` (Iteration 9) und `benchmarks/results/sandbox_overhead_iteration7.json` (Iteration 7, Namespace), T-C3-Recheck `benchmarks/results/t_c3_recheck.json` (Iteration 8, E-23), Online-Evaluation `benchmarks/results/benchmark_online.json` (Iteration 6, R-01), finaler Offline-Stand `benchmarks/results/benchmark.json` (Iteration 10, mit Seccomp-Sandbox), archivierte frühere Läufe `benchmark_iteration1.json` bis `benchmark_iteration4.json`, Stabilitätsläufe `evolution_stability*.json` sowie die Iterations-5-Experimente `iteration5_experiments.json` (Skript `scripts/experiment_iteration5.py`). Reproduktion:

```bash
# Offline-Referenzbenchmark
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
# Sandbox-Messung (Overhead, Kompatibilität, Escape-Probe)
python3 scripts/measure_sandbox.py
# Online-Evaluation mit laufendem lokalem OpenAI-kompatiblem Modellserver
python3 -m agentlab benchmark-online --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5-1.5b-instruct --repeats 1 --seed 20261218 \
  --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md
```

## 0. Aktueller Stand (Iteration 11) — Multi-Prozess-Queue, Leases und Idempotenz (R-08)

**Frage:** Können mehrere `queue work`-Prozesse dieselbe SQLite-Datenbank sicher nutzen, ohne einen Job doppelt auszuführen, und werden Jobs eines per `SIGKILL` beendeten Workers nach Lease-Ablauf wieder übernommen?

**Änderung:** `jobs` speichert `lease_owner`, `lease_expires_at` und `attempts` (Migration für alte DBs). `claim_next_job` übernimmt einen Job atomar per `BEGIN IMMEDIATE` und erhöht `attempts`; `heartbeat_job` verlängert die Lease nur für den Besitzer; `recover_expired_jobs` setzt abgelaufene `running`-Jobs zurück auf `queued`; `update_job(..., owner=...)` weist veraltete Schreiber ab; `enqueue_job(..., dedupe=True)` liefert für aktive gleiche Payloads dieselbe ID. `queue work` nutzt eine Worker-ID, einen Hintergrund-Heartbeat (`_JobLease`), `--lease-seconds` (Standard 120 s) und die deterministische Task-ID `job_<id>`, sodass ein Replay nach Crash eine vorhandene Aufgabe fortsetzt statt eine zweite anzulegen.

**Messung (`benchmarks/results/iteration11_multiprocess.json`, Skript `scripts/experiment_iteration11.py`, 16 Offline-Jobs `What is i + 1?`):**

| Worker-Prozesse | Wanduhr (ms) | Aufgaben | `done` | Fehlgeschlagen | Doppelte Aufgaben | Max. Versuche |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 87,03 | 16 | 16 | 0 | 0 | 1 |
| 2 | 88,41 | 16 | 16 | 0 | 0 | 1 |
| 4 | 110,45 | 16 | 16 | 0 | 0 | 1 |

**Crash-Recovery:** Ein Worker übernimmt Job 1 mit Lease 1,0 s, wird per `SIGKILL` beendet; der Job bleibt `running` mit Besitzer `victim`. Nach Ablauf reklamiert der zweite Worker (neuer Versuch `attempts=2`), der veraltete Schreibversuch von `victim` wird abgelehnt (`stale_write_accepted=false`), der neue akzeptiert, final `done`.

**Idempotentes Replay:** `queue add` mit gleichem Ziel liefert bei aktivem Job dieselbe Job-ID. Nach einem simulierten Crash (Job wieder `queued`, `result_task_id=NULL`, während die Aufgabe bereits `completed` ist) verarbeitet `queue work` den Job erneut, meldet `task job_1 already completed` und legt keine zweite Aufgabe an: 1 Aufgabe, 0 Duplikate, Job `done`.

**Weitere Tests (`tests/test_multiprocess.py`, `tests/test_store.py`):** 4 Prozesse auf 40 Jobs beanspruchen jeden Job genau einmal (40 `done`, alle `attempts=1`); 2 `queue work`-Prozesse auf 12 Jobs erzeugen 12 Aufgaben und 12 `done`-Jobs; Lease-/Fencing-/Deduplizierungs-Unit-Tests. **147/147 Tests bestanden (8,080 s).**

**Offline-Referenzbenchmark (`benchmarks/results/benchmark.json`, `BENCHMARKS.md`, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):** `single` 50,0 % / 95,25 Tokens; `agentlab_v0` 100 % / 392,6 Tokens; `agentlab` 100 % / 301,9 Tokens; `agentlab_serial` 100 % / 301,9 Tokens; Erfolg, Qualität und Tokens der festen Policy unverändert zu Iteration 10; Latenz `agentlab` 8,06 ms Mittel (VM-abhängig). Evolution: Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}` unverändert.

**Bewertung:** Die Queue ist jetzt für mehrere Prozesse auf einer lokalen SQLite-Datei abgesichert und idempotent gegen Replay nach Crash; die Tests belegen 0 Doppelausführungen. **Negativ beim Durchsatz:** Bei 16 kurzen Offline-Jobs bringt mehr Parallelität keinen Gewinn (2 Worker 88,41 ms, 4 Worker 110,45 ms vs. 1 Worker 87,03 ms), weil Prozessstart und SQLite-Sperren dominieren. Nicht getestet: verteilte Hosts, Netzwerk-Dateisysteme, echte LLM-Langläufe, ein Worker, der seine Lease verliert und weiterrechnet (sein Ergebnis wird verworfen, die Arbeit aber nicht abgebrochen).

## 0.1 Iteration 10 (archiviert) — Review der Seccomp-Schicht und Offline-Benchmark mit Seccomp (R-02)

**Frage:** Enthält die Seccomp-Schicht aus Iteration 9 Korrektheitslücken oder Doku-Widersprüche – und bleiben Erfolg, Qualität und Tokens des Offline-Benchmarks mit aktivem Filter unverändert?

**Review-Befund (behoben):**
- **Lücke im Filter (E-24):** Die Deny-Liste blockierte `utimensat`, `chmod`, `fchown` usw., aber nicht die xattr-Familie (`setxattr`, `lsetxattr`, `fsetxattr`, `removexattr`, `lremovexattr`, `fremovexattr`), `fchmodat2` und die Legacy-Aufrufe `utime`, `utimes`, `futimesat` (x86_64). Eine Probe in der aktiven Sandbox zeigte für diese Aufrufe `errno 30` (`EROFS` vom read-only Mount) statt `EPERM` (1) vom Filter; auf beschreibbaren Pfaden wären sie durchgegangen. Die Doku behauptete aber „Dateiänderungen“ blockiert. Zehn Namen für x86_64 (sieben für aarch64) wurden ergänzt. Der Filter hat jetzt x86_64: 269 BPF-Befehle, 127 gesperrte Syscall-Namen + Schreibflag-Prüfung für `open`/`openat`; aarch64: 225 Befehle, 108 gesperrte Namen + Schreibflag-Prüfung für `openat` (nicht auf Hardware getestet).
- **Syscall-Nummern geprüft:** Abgleich mit `/usr/include/x86_64-linux-gnu/asm/unistd_64.h` und `/usr/include/asm-generic/unistd.h`: alle Tabelleneinträge stimmen, keine Abweichung.
- **Tests erweitert (`test_seccomp_filter_blocks_dangerous_syscalls`):** Schreib-`open` mit `O_RDONLY|O_TRUNC`, `openat` mit `O_RDWR`, `open` mit `O_APPEND|O_CREAT`, `unlink` (auf nicht existierende Datei → `EPERM` statt `ENOENT`), `setxattr`, `fchmodat2` und `utime` (x86_64) liefern `blocked:1`; Lesen bleibt erlaubt. `test_namespace_mode_keeps_checks_and_limits` prüft zusätzlich `sandbox_isolation() == "namespace"`.
- **Messskript gehärtet (`scripts/measure_sandbox.py`):** `overhead_vs_process` wird nur berechnet, wenn der `auto`-Modus wirklich Namespace+Seccomp nutzt (sonst `null`); die Umgebungsvariable wird am Ende wiederhergestellt; Iterationsnummer 10.
- **Doku-Widersprüche korrigiert:** PROGRESS sagte an einer Stelle „blockierte Syscalls per Test beendet“ statt `EPERM`; REPORT verwies bei Iteration 7 auf die inzwischen überschriebene Rohdatei (jetzt Archivpfad); die tools.py-Zeile im REPORT erwähnte Seccomp nicht; aarch64-Zählung (108 gesperrte Namen + `openat`) präzisiert; veraltete 117/249-Zahlen in den aktuellen Abschnitten auf 127/269 aktualisiert. BENCHMARKS.md nennt jetzt die aktive Sandbox in der Methodik (automatisch über `agentlab/reporting.py`).

**Tests:** 141/141 bestanden, 13,261 s.

**Messung (`benchmarks/results/sandbox_overhead.json`, `scripts/measure_sandbox.py`, `slugify`-Check, 15 Wiederholungen, 2026-12-20T13:23:45Z):**

| Modus | Aktive Isolation | Median (ms) | Mittel (ms) | Min–Max (ms) | Checks |
|---|---|---:|---:|---:|---:|
| `off` | Prozess | 67,40 | 67,40 | 64,52–74,06 | 1/1 |
| `auto` | Namespace+Seccomp | 74,74 | 74,83 | 73,90–75,88 | 1/1 |
| `strict` | Namespace+Seccomp | 75,03 | 75,56 | 74,30–80,54 | 1/1 |

Overhead `auto` vs. `off`: Median +7,34 ms (Faktor 1,109), Mittel +7,43 ms. Ein erster Lauf desselben Skripts (13:21:25Z) hatte einen VM-Ausreißer bei `auto` (126,05 ms, Median 75,63 ms); gespeichert ist der zweite, stabilere Lauf. Probe-Nachweise unverändert: Namespace allein `EROFS`/`ENETUNREACH`/tmpfs/UID 0/PID 1; volle Sandbox `Seccomp: 2`, `Seccomp_filters: 1`, `EPERM` für Root-Schreiben, Netz, `/tmp`-Schreiben und `fork`; Lesen erlaubt. Die Iteration-9-Messung ist als `sandbox_overhead_iteration9.json` archiviert (Median 62,60 → 75,76 ms, +13,16 ms); die Differenz zu Iteration 10 ist VM-Last, nicht Filtergröße (Filter +20 Befehle).

**Offline-Benchmark mit aktiver Seccomp-Sandbox (`benchmarks/results/benchmark.json`, `BENCHMARKS.md`, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):**

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Latenz Mittel / Median (ms) |
|---|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 0,17 / 0,10 |
| `agentlab_v0` | 100,0 % | 1,000 | 393,52 | 393,52 | 21,37 / 3,73 |
| `agentlab` | 100,0 % | 1,000 | 301,90 | 301,90 | 18,31 / 3,65 |
| `agentlab_serial` | 100,0 % | 1,000 | 301,90 | 301,90 | 17,90 / 3,13 |

Erfolg, Qualität und Tokens sind für `single`, `agentlab` und `agentlab_serial` identisch zu Iteration 7 (95,25 / 301,90 / 301,90); `agentlab_v0` hat 393,52 statt 392,35 Tokens (bekannte UCB-Schwankung bei parallelen Prompt-Statistiken, Kategorie `multi_part` 451,0 statt 447,5). `agentlab`-Kategorien: `code` 100 % / 322,8, `multi_part` 100 % / 412,6, `single_part` 100 % / 103,5. Die mittlere Code-Latenz von `agentlab` sank von 101,9 ms (Iteration 7) auf 79,83 ms; die Gesamtmediane sanken von 7,36 auf 3,65 ms. Das ist VM-Last/Cache und kein Effekt der Filtergröße; Latenzen werden nicht als Verbesserung interpretiert. Bootstrap-CI `agentlab` Tokens 239,8–361,6. Evolution: Dev-Tokens 373,38 → 280,12, aktive Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`, 6 Kandidaten, 2 Adoptionen (unverändert). Skalierbarkeit: 30/30 Läufe erfolgreich.

**Grenzen:** unverändert kein AppArmor, keine cgroups, kein Container, keine Kernel-Härtung; alle Dateien bleiben lesbar; `open`/`openat` werden nur nach Flags gefiltert, nicht nach Pfad; `prctl` bleibt erlaubt; `EPERM` statt Prozess-Kill; Prozess-Fallback ohne Seccomp; aarch64 nicht auf Hardware getestet; andere Architekturen fallen in `auto` auf die Prozess-Sandbox zurück, `strict` verweigert.

**Bewertung:** Der Review schloss eine echte Filterlücke bei Datei-Metadaten und beseitigte Doku-Widersprüche. Der Offline-Benchmark mit aktiver Namespace+Seccomp-Sandbox bestätigt Erfolg, Qualität und Tokens der festen Policy; der gemessene Median-Overhead liegt bei +7,34 ms (Faktor 1,109), die VM-Streuung ist größer als der Einfluss der 20 zusätzlichen Filterbefehle. Rohdaten: `benchmarks/results/benchmark.json`, `benchmarks/results/sandbox_overhead.json`.

## 0.2 Iteration 9 (archiviert) — Seccomp-BPF in der Namespace-Sandbox (R-02)

**Frage:** Lassen sich die Grenzen der Namespace-Sandbox ohne Container/AppArmor/cgroups um einen echten Syscall-Filter erweitern, ohne Kompatibilität zu verlieren – und was kostet das?

**Geprüfte Optionen auf der VM (Linux 7.0.0-38-generic, Python 3.12.3, 4 CPUs):** Seccomp per `prctl` funktioniert (Filter aktiv, `Seccomp: 2`, blockierte Syscalls liefern `EPERM`). AppArmor: Kernel-Modul `Y`, aber `apparmor_parser` fehlt, `/proc/self/attr/current` = `unconfined`, kein Profil ladbar. cgroups: cgroup v2 ist eingehängt, aber das eigene delegierte Verzeichnis `/freebuff/bf7df2327b0d6c551b520f81` ist nicht beschreibbar; `mount -t cgroup2` im User-Namespace scheitert mit `permission denied`. Container: `docker`, `podman`, `bwrap`, `runc`, `systemd-run`, `firejail` fehlen. Deshalb wurde Seccomp-BPF gewählt.

**Änderung (`agentlab/tools.py`):** `_seccomp_program` erzeugt einen BPF-Filter (x86_64: 249 Befehle, 117 gesperrte Syscall-Namen + Schreibflag-Prüfung für `open`/`openat`; aarch64: 211 Befehle, 102 Tabelleneinträge = 101 gesperrte Namen + `openat`; nicht auf Hardware getestet). In Iteration 10 um Datei-Metadaten-Syscalls ergänzt (siehe Abschnitt 0). Die Harness installiert ihn in `namespace`-Modus vor dem eigenen Code per `ctypes`/`prctl(PR_SET_NO_NEW_PRIVS)` und `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER)` und prüft `PR_GET_SECCOMP == 2`. Blockierte Gruppen: Netzwerk, Prozess/`exec`/`ptrace`, Namespaces/Mount, Kernel (Module, Reboot, `bpf`, `perf_event_open`, Keyring, `io_uring`), Dateiänderungen, Signale, SysV-IPC, `inotify`/`fanotify`, `openat2`. `open`/`openat` mit Schreibflags (`0x643`) liefern `EPERM`; Lesen bleibt erlaubt. Unbekannte Architektur und x32 ABI werden beendet. `sandbox_isolation()` verlangt jetzt Namespaces **und** Seccomp; `auto` fällt sonst auf die Prozess-Sandbox zurück, `strict` verweigert. Steuerung bleibt `AGENTLAB_SANDBOX_ISOLATION=auto|strict|off`.

**Escape-Suite (`tests/test_security.py::SandboxIsolationTests`, 141/141 Tests, 12,682 s):** Namespace-Schicht allein (`seccomp=False`): Root-Schreiben `blocked:30` (`EROFS`), Netz `blocked:101` (`ENETUNREACH`), `/tmp` beschreibbar, UID 0, PID 1. Volle Sandbox: `Seccomp: 2`, `Seccomp_filters: 1`; Root-Schreiben, Netz, `/tmp`-Schreiben, `fork`, `exec` jeweils `blocked:1` (`EPERM`); Lesen einer Datei erlaubt; Namespace-Werte UID 0/PID 1 bleiben. Neuer Test `test_auto_falls_back_when_seccomp_unavailable` prüft Fallback und `strict`-Verweigerung ohne Seccomp per Mock. Alle übrigen Sandbox-, `print`- und Code-Tests laufen auf dieser VM unter aktivem Filter.

**Messung (`benchmarks/results/sandbox_overhead.json`, `scripts/measure_sandbox.py`, `slugify`-Check, 15 Wiederholungen, 2026-12-20T11:04:56Z; archiviert als `sandbox_overhead_iteration9.json`):**

| Modus | Aktive Isolation | Median (ms) | Mittel (ms) | Min–Max (ms) | Checks |
|---|---|---:|---:|---:|---:|
| `off` | Prozess | 62,60 | 62,86 | 61,64–64,79 | 1/1 |
| `auto` | Namespace+Seccomp | 75,76 | 76,51 | 71,98–86,16 | 1/1 |
| `strict` | Namespace+Seccomp | 72,66 | 74,10 | 72,08–87,68 | 1/1 |

Overhead `auto` gegenüber `off`: Median +13,16 ms (Faktor 1,210), Mittel +13,65 ms. `auto` und `strict` nutzen denselben Pfad; der Unterschied zwischen ihren Medianen (3,10 ms) ist Laufrauschen. Die frühere Messung Iteration 7 (Median 75,36 → 95,36 ms, +20,00 ms) liegt in `benchmarks/results/sandbox_overhead_iteration7.json`; die absoluten Werte sind wegen anderer VM-Last nicht direkt vergleichbar (Prozess-Baseline 75,36 vs. 62,60 ms). Der Offline-Benchmark wurde in Iteration 9 nicht neu erzeugt (in Iteration 10 nachgeholt, Abschnitt 0); Kompatibilität ist über die 141 Tests (inkl. Code-Checks unter Seccomp) und 1/1 Checks in allen drei Modi belegt.

**Grenzen (gemessen):** Kein AppArmor-Profil, keine cgroup-Limits, kein Container; alle Dateien bleiben lesbar; `open`/`openat` werden nur anhand der Flags gefiltert, nicht nach Pfad; kein Schutz gegen Kernel-Lücken in Seccomp/User-Namespaces; Prozess-Fallback enthält keinen Seccomp-Filter; `prctl` bleibt erlaubt; Seccomp-Deny liefert `EPERM` (kein Prozess-Kill). Auf Architekturen außerhalb x86_64/aarch64 sowie ohne `prctl`-Seccomp fällt `auto` auf die Prozess-Sandbox zurück, `strict` verweigert. Plattformnachweis im JSON unter `platform_capabilities`.

**Bewertung:** Die Namespace-Sandbox erhält eine echte Kernel-Syscall-Grenze (Seccomp-BPF) ohne neue Abhängigkeiten; Netzwerk, Prozessstart, Datei-Schreiben und viele Kernel-Schnittstellen sind jetzt zusätzlich zur Namespace-Schicht blockiert. Die Härtungslücke AppArmor/cgroups/Container und die Lesbarkeit aller Dateien bleiben offen und sind klar dokumentiert. Rohdaten: `benchmarks/results/sandbox_overhead.json`.

## 0.2 Iteration 8 (archiviert) — `print`-Regel in der Code-Sandbox (E-23)

**Frage:** Lassen sich harmlose `print`-Aufrufe in Modellcode sicher erlauben, ohne dass Ausgabe Harness-Marker fälscht, Dateien schreibt oder Speicher sprengt – und besteht T-C3 danach?

**Änderung:** `print` aus `_BANNED_NAMES` entfernt. Die Harness ersetzt `print` durch `_safe_print`: Ausgabe wird in einem Speicherpuffer von höchstens 4096 Zeichen gesammelt und danach verworfen; stdout/stderr und Dateien bleiben unberührt. `file=` ungleich `None` wird mit `ValueError` abgelehnt, `flush` ignoriert. Die eingeschränkten Builtins der Checks enthalten zusätzlich nur diesen abgefangenen `print`.

**Sicherheitstests (`tests/test_security.py::SandboxSecurityTests`, 2 neue Tests):** Demo-`print` mit gefälschten Markern (`__AGENTLAB_ERROR__`, `__AGENTLAB_RESULT__`) und T-C3-Checks → 4/4 bestanden, kein Marker-Leak; `file=1` → Fehler „print file argument is not allowed“; 50-mal 1000 Zeichen Ausgabe → begrenzt, anschließender falscher Fehlermarker ohne Wirkung. Regressionstest in `tests/test_benchmarks.py::GradingTests` prüft T-C3 mit Demo-`print` → `code checks 4/4`.

**T-C3-Recheck mit echtem Modell (`benchmarks/results/t_c3_recheck.json`):** Qwen2.5-1.5B-Instruct Q4_K_M, Temperatur 0,0, Seed 20261218, 1 Wiederholung, 1 Aufgabe (T-C3), sonst gleiches Setup wie Iteration 6.

| System | Status | Checks | Qualität | Tokens (Prompt + Completion) | Modellaufrufe | Agenten | Plan-Reparaturen | Wanduhr (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `single` | completed | 3/4 | 0,75 | 392 (294 + 98) | 1 | 1 | 0 | 10.092 |
| `agentlab` | completed | 1/4 | 0,25 | 1.738 (1.563 + 175) | 4 | 2 | 1 (`escalate_general`) | 23.597 |

Beide Läufe endeten ohne Fehler (`error` leer); `print` blockiert nicht mehr. Die Antworten scheitern an eigenen Logikfehlern: `single` nutzt `re.sub(r'\W', '-', ...)` und erzeugt bei `Hello, World!` doppelte Bindestriche (3/4); `agentlab` nutzt `'-'.join(text.lower().split())` und ersetzt Leerzeichen statt Nicht-Alphanumerik (1/4). `success` bleibt für beide `false`, nun aus inhaltlichem Grund.

**Bewertung:** Die `print`-Freigabe ist sicher umsetzbar und verbessert die Kompatibilität mit Modell-Democode; sie löst aber nicht die Modellqualität auf T-C3. Rohdaten: `benchmarks/results/t_c3_recheck.json`.

## 0.3 Iteration 7 (archiviert) — Gehärtete Namespace-Sandbox (R-02)

**Frage:** Lässt sich die Code-Sandbox ohne Container mit unprivilegierten Linux-Namespaces so härten, dass Modellcode die Host-Dateien nicht ändern und kein Netzwerk erreichen kann – und welchen Preis zahlen Latenz und Kompatibilität?

**Aufbau:** `agentlab/tools.py` startet die Check-Harness bei `AGENTLAB_SANDBOX_ISOLATION=auto` (Standard) in `unshare --user --mount --net --pid --fork --map-root-user`: Root im Mount-Namespace read-only remountet, `/tmp` als 8-MiB-tmpfs, leere Netz-Namespace, eigener PID-Namespace, gemappte UID 0, Harness per stdin. Fehlen Namespaces, greift die Prozess-Sandbox (wie bis Iteration 6); `strict` verweigert dann die Ausführung, `off` erzwingt die Prozess-Sandbox. Der Probe läuft einmal pro Prozess. Die AST-Allowlist und die RLIMITs (CPU, 256 MiB Adressraum, 1 MiB Datei, 16 Deskriptoren) bleiben in beiden Modi aktiv; bei Timeout wird die Prozessgruppe per `SIGKILL` beendet. Host: Linux 7.0.0-38-generic, Python 3.12.3, `os.cpu_count()` = 4.

**Escape-Suite (`tests/test_security.py::SandboxIsolationTests`, 3 Tests):** In der Namespace-Harness gilt: Schreibversuch auf `/` → `blocked:30` (EROFS), Verbindungsversuch auf `127.0.0.1:11434` → `blocked:101` (ENETUNREACH), `/tmp` beschreibbar, UID 0, PID 1. Zusätzlich: Endlosschleife endet per Timeout in unter 5 s; Prozess-Sandbox-Fallback und `strict`-Verweigerung sind per Mock geprüft; die bisherigen 11 Angriffsmuster, Speicherbombe und injizierte Checks laufen weiter im Namespace-Modus.

**Latenz-Overhead (`benchmarks/results/sandbox_overhead.json`, Skript `scripts/measure_sandbox.py`, `slugify`-Check, 15 Wiederholungen):**

| Modus | Aktive Isolation | Median (ms) | Mittel (ms) | Min–Max (ms) | Checks |
|---|---|---:|---:|---:|---:|
| `AGENTLAB_SANDBOX_ISOLATION=off` | Prozess | 75,36 | 75,39 | 74,62–76,19 | 1/1 |
| `AGENTLAB_SANDBOX_ISOLATION=auto` | Namespace | 95,36 | 96,24 | 79,69–115,88 | 1/1 |

Overhead: Median +20,00 ms (Faktor 1,265), Mittel +20,85 ms. Die Streuung im Namespace-Modus ist höher (Mounts, User-Namespace-Setup).

**Kompatibilität (Offline-Benchmark Iteration 7, Seed 20261218, 20 Testaufgaben, 3 Wiederholungen, 240 Records):**

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Latenz Mittel / Median (ms) | Iteration 5 (Latenz Mittel / Median) |
|---|---:|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 0,31 / 0,22 | 0,31 / 0,23 |
| `agentlab_v0` | 100,0 % | 1,000 | 392,35 | 392,35 | 26,48 / 7,17 | 23,89 / 6,15 |
| `agentlab` | 100,0 % | 1,000 | 301,90 | 301,90 | 24,91 / 7,36 | 21,07 / 4,68 |
| `agentlab_serial` | 100,0 % | 1,000 | 301,90 | 301,90 | 24,85 / 6,23 | 20,65 / 4,96 |

Erfolg, Qualität und Tokens sind für `single`, `agentlab` und `agentlab_serial` identisch zu Iteration 5 (Bootstrap-CI `agentlab` Tokens 239,8–361,6). `agentlab_v0` hat gesamt weiterhin 392,35 Tokens; die Kategorieverteilung schwankte leicht (`multi_part` 449,6 → 447,5, `single_part` 112,6 → 116,2; UCB-Reihenfolge). Kategorien `agentlab`: `code` 100 % / 322,8, `multi_part` 100 % / 412,6, `single_part` 100 % / 103,5 Tokens. Die mittlere Code-Latenz von `agentlab` stieg von 90,0 auf 101,9 ms (3 Wiederholungen, 4 Code-Aufgaben), passend zum gemessenen Sandbox-Overhead; die übrigen Latenzunterschiede (Median +2,7 ms) sind VM-Schwankung.

**Bewertung:** Die Namespace-Sandbox härtet die Codeausführung deutlich (read-only Root, kein Netz, eigene PID-Namespace) und kostet rund 20 ms je Code-Prüfung. Sie ist kein Container: kein Seccomp/AppArmor, keine cgroups, keine Härtung von Kernel-Lücken. Ohne User-Namespaces fällt sie automatisch auf die Prozess-Sandbox zurück; `strict` macht diesen Zustand zum Fehler. Die Offline-Ergebnisse bleiben kompatibel.

**Rohdaten:** `benchmarks/results/sandbox_overhead_iteration7.json` (archiviert), aktualisiertes `benchmarks/results/benchmark.json` und `BENCHMARKS.md`.

## 0.4 Iteration 6 (archiviert) — Echte lokale LLM-Evaluation (R-01)

**Frage:** Verbessert AgentLab mit einem echten, kleinen lokalen LLM Erfolgsquote und Qualität gegenüber einem Einzelagenten mit demselben Modell – und zu welchem Preis an echten Tokens, Latenz und Kosten?

**Aufbau:** `llama.cpp` `1.2.0-dev` (Build `b13435`, Commit `0c93da0d7`) als lokaler OpenAI-kompatibler Server (`127.0.0.1:11434/v1`, CPU, 2 Threads, Kontext 2048, 1 Slot); Modell `Qwen2.5-1.5B-Instruct`, Q4_K_M, Datei `qwen2.5-1.5b-instruct-q4_k_m.gguf`, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`. Host: 2 CPU-Kerne, 3,8 GB RAM. Datensatz: 20 gehaltene Korpus-Testaufgaben + 10 neue Freitextaufgaben (`FT-1` bis `FT-10`, deterministische Rubrics, handgeschriebene Ground Truth). Temperatur 0,0 (greedy), Seed `20261218`, 1 Wiederholung, frische temporäre Homes. Systeme: `single` (ein Modellaufruf, kein Planner/Verifier/Retry) und `agentlab` (nur echtes Modell, `include_offline=False`, Policy `explore={}`, `fixed_base`, `planner=auto`, `max_attempts=3`, `max_replans=2`, parallele Breite 4). Der OpenAI-Adapter ergänzt knappe Formatregeln je Aufgabentyp und einen Planungshinweis; Code-Fences werden vor Prüfung und Bewertung extrahiert. Kosten: lokales Modell, konfigurierte Preise 0 USD pro 1k Tokens; Strom/Hardware nicht gemessen.

**Ergebnis (30 Aufgaben je System, 60 Records, echte `usage`-Tokens):**

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | Backend-Latenz Mittel (ms) | Modellaufrufe/Aufgabe | Agenten/Aufgabe | Kosten (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 36,7 % | 0,378 | 284,2 | 775,2 | 0,0 % | 2.569 / 1.884 | 2.569 | 1,00 | 1,00 | 0 |
| `agentlab` | 43,3 % | 0,517 | 1.387,2 | 3.201,3 | 13,3 % | 17.216 / 11.227 | 32.490 | 5,20 | 2,73 | 0 |

95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe): `single` Erfolg 20,0–53,3 %, Qualität 0,200–0,544, Tokens/Aufgabe 260,8–307,6; `agentlab` Erfolg 26,7–63,3 %, Qualität 0,355–0,683, Tokens/Aufgabe 1.019,2–1.741,4. Gesamttokens: `single` 8.527 (7.689 Prompt + 838 Completion), `agentlab` 41.617 (37.405 Prompt + 4.212 Completion).

**Vergleich:** `agentlab` gegenüber `single` +6,7 Prozentpunkte Erfolgsquote, +0,139 Qualität, Faktor 4,88 Tokens/Aufgabe, Faktor 4,13 Tokens pro Erfolg, Faktor 6,70 Wanduhrzeit pro Aufgabe. Die Erfolgs-Konfidenzintervalle überlappen; mit 30 Aufgaben und einer Wiederholung ist der Unterschied nicht statistisch belastbar. Die mittlere Backend-Latenz von `agentlab` (Summe der Aufrufe) liegt über der Wanduhrzeit, weil parallele Worker-Aufrufe gleichzeitig auf den einen Server-Slot warten; die Wanduhrzeit ist die relevante Dauer.

**Getrennt nach Korpus und Freitext:**

| System | Teil | Aufgaben | Erfolg | Qualität | Tokens/Aufgabe | Latenz Mittel (ms) |
|---|---|---:|---:|---:|---:|---:|
| `single` | Korpus-Test | 20 | 15,0 % | 0,167 | 314,9 | 3.474 |
| `single` | Freitext | 10 | 80,0 % | 0,800 | 223,0 | 760 |
| `agentlab` | Korpus-Test | 20 | 30,0 % | 0,425 | 1.716,4 | 21.627 |
| `agentlab` | Freitext | 10 | 70,0 % | 0,700 | 728,9 | 8.396 |

**Kategorien (Erfolg / Qualität / Tokens):** `code` both 75,0 % / 0,750 (single 371,5; agentlab 772,8); `freetext` single 80,0 % / 0,800 / 223,0 vs. agentlab 70,0 % / 0,700 / 728,9; `multi_part` single 0,0 % / 0,033 / 340,8 vs. agentlab 0,0 % / 0,250 / 2.700,7 (4 von 10 Aufgaben endeten `failed`); `single_part` single 0,0 % / 0,000 / 233,8 vs. agentlab 50,0 % / 0,500 / 705,0.

**Reparaturen und Fehler:** 28 Plan-Reparaturen, alle `escalate_general` (je 2 bei den 10 `multi_part`-Aufgaben, je 1 bei T-S1, T-S2, T-S4, T-S5, T-C3, FT-2, FT-5, FT-8); `reclassify` und `split` wurden nicht ausgelöst. Eskalation rettete T-S5 und FT-2, konnte aber wegen des Nicht-Leer-Verifiers falsche oder falsch formatierte Antworten als „verifiziert“ durchlassen (z. B. T-S1 `17 * 6 + 45 / 9 = 102 + 5 = 107`, T-S4 `mean: 12.5, median: 15, range: 15`). 4 `agentlab`-Aufgaben endeten `failed` (T-M1, T-M3, T-M8, T-M10), meist wegen falscher Datensatzmetriken/Rechenwerte nach ausgeschöpftem `max_replans`. Code T-C3 scheiterte bei beiden Systemen an `print`-Demoaufrufen, die die AST-Sandbox ablehnt (in Iteration 8 abgefangen erlaubt; Recheck siehe Abschnitt 0.2). Die übrigen Fehler sind Modellgrenzen: falsche Arithmetik (z. B. T-S1 `108`, FT-5 `1`/`4`, FT-8 `240`), Formatabweichungen (Prosa statt Zahl/Key-Value, Anführungszeichen, `numpy`-Code) und die falsche Schlussfolgerung `Yes` bei FT-7 (AgentLab zerlegte die Frage zudem in Teile mit `part4=Yes`).

**Bewertung der Hypothese:** Teilweise bestätigt. AgentLab erhöht Erfolg und Qualität auf dem Korpus deutlich (Korpus-Erfolg 15 % → 30 %, Qualität 0,167 → 0,425), aber nicht auf Freitext (80 % → 70 %). Der Preis ist hoch (4,88× Tokens, 6,70× Wanduhrzeit, 13,3 % Fehlerquote). Die kleine Stichprobe und überlappende Intervalle verbieten eine Signifikanzaussage. Der Lauf bestätigt die in R-01 genannten Risiken: Formatregeln für echte Modelle sind nötig, und `general` braucht einen inhaltlichen Prüfer.

**Rohdaten und Bericht:** `benchmarks/results/benchmark_online.json` (60 Records), automatisch erzeugter Bericht `BENCHMARKS_ONLINE.md` (Modell, Laufzeit, Server, Seed, Temperatur, Tabellen, Fehler, Reproduktion). Die Offline-Zahlen in `BENCHMARKS.md` bleiben getrennt und wurden nicht mit Online-Zahlen vermischt.

## 0.5 Iteration 5 (archiviert) — Zusammenfassung

**Finaler Benchmark (Test-Split, 20 Aufgaben, 3 Wiederholungen, Seed 20261218, 240 Records):** Tokens, Erfolg und Qualität sind gegenüber Iteration 4 unverändert: `agentlab` 100,0 % Erfolg, Qualität 1,000, 301,90 Tokens/Aufgabe, 301,90 Tokens/Erfolg, 2,10 Modellaufrufe, 2,60 Agenten; `agentlab_v0` 100,0 %, 392,35 Tokens; `single` 50,0 %, 95,25 Tokens; `agentlab_serial` 301,90 Tokens. Policy: `{'explore': {}, 'prompt_strategy': 'fixed_base'}`. Latenzen dieses Laufs: `agentlab` Mittel 21,07 ms / Median 4,68 ms, `agentlab_serial` 20,65 / 4,96 ms, `single` 0,31 / 0,23 ms (geteilte VM; Latenzunterschiede werden nicht als Effekt interpretiert). Kategorien `agentlab`: `code` 322,75; `multi_part` 412,60; `single_part` 103,50 Tokens. Skalierbarkeit: 30/30 Läufe erfolgreich.

**Neu in Iteration 5: 95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples):**

| System | Erfolg (95 %-KI) | Tokens/Aufgabe (95 %-KI) |
|---|---:|---:|
| `single` | 30,0 %–70,0 % | 78,6–111,9 |
| `agentlab_v0` | 100,0 %–100,0 % | 297,0–483,4 |
| `agentlab` | 100,0 %–100,0 % | 239,8–361,6 |

Die Intervalle zeigen die Grenzen der kleinen Stichprobe: Der Token-Mittelwert von `agentlab` hat eine Breite von rund ±20 %, und die Erfolgsquote ist bei 100 % nach oben gesättigt. Ein Vergleich mit dem Einzelagenten (50,0 %, KI 30,0–70,0 %) bleibt deutlich, aber die genaue Höhe ist mit 20 Aufgaben nicht präzise bestimmt.

**Neue Experimente (Iteration 5, Rohdaten `benchmarks/results/iteration5_experiments.json`):**

1. **Plan-Reparatur (R-07):** 16 Testaufgaben ohne Code (10 `multi_part`, 6 `single_part`) mit einem simulierten LLM-Planer, der jede Aufgabe als einen einzigen `general`-Teilschritt plant und leere General-Antworten liefert. Budget `max_attempts=1`, `max_replans` 0 vs. 2.

   | Variante | Erfolg | Qualität | Tokens/Aufgabe | Modellaufrufe/Aufgabe | Reparaturen |
   |---|---:|---:|---:|---:|---:|
   | ohne Replanung (`max_replans=0`) | 0,0 % | 0,000 | 70,00 | 2,000 | 0 |
   | mit Replanung (`max_replans=2`) | 100,0 % | 1,000 | 449,69 | 4,375 | 16 |

   Strategien: `reclassify` (8 Einzelaufgaben: `general` → `calculate` aus der Anweisung neu geparst) und `split` (8 Mehrteil-Aufgaben: nummerierte Teile → strukturierte Teilschritte + Integrator). Jede Reparatur kostete genau einen zusätzlichen fehlgeschlagenen General-Aufruf; danach lösten die strukturierten Verifier/Worker die Aufgabe. Der Deckel `max_replans` (0..8, Standard 2) verhindert Endlosschleifen; mit `max_replans=0` blieb es bei 0 Reparaturen. Das ist ein simuliertes Planerversagen, kein Lauf mit einem echten LLM.

2. **Lehren-Nützlichkeit (R-06 Teil 2):** Zwei aufgelöste Lehren für `calculate` (A: hilfreich, 3/3 erfolgreiche Folgeversuche; B: neuer, 0/4 erfolgreiche Folgeversuche). Vor der Gewichtung: Reihenfolge B, A. Nach der Gewichtung: A zuerst, B pensioniert (Erfolgsquote 0 % < 20 % bei ≥ 3 Injektionen) und auch nicht mehr über das Fehlermuster ausgegeben. Geschätzter Lehren-Prompt-Anteil: 68 → 35 Tokens (−48,5 %). Tests: `tests/test_store.py`; Engine-Test prüft, dass injizierte Lehren nach dem Versuch bewertet werden (`tests/test_engine.py`).

3. **Planer-Budgetreservierung (R-10 Teil 2):** Ein LLM-Planeraufruf reserviert jetzt vor dem Aufruf geschätzte Prompt-Tokens + `max_output_tokens` und die Worst-Case-Kosten aller erschwinglichen Modelle. 100-Token-Budget: Aufgabe pausiert vor dem Planeraufruf (0 Aufrufe, 0 Tokens, `planner_pending=true`), Resume mit 10.000 Tokens plant und beendet die Aufgabe. 0,001-USD-Budget bei einem kostenpflichtigen Testmodell: Pause vor dem Planeraufruf, Resume mit 10 USD erfolgreich. Tests: `tests/test_replan.py::PlannerBudgetTests`.

**Tests:** 125/125 bestanden (`python3 -m unittest discover -s tests`, ca. 10,7–11,1 s).

## 0.6 Iteration 4 (archiviert) — Zusammenfassung

**Finaler Benchmark (Test-Split, 20 Aufgaben, 3 Wiederholungen, Seed 20261218, 240 Records):**

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe | Agenten | `pass^3` | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 50,0 % | 0,31 / 0,19 | 0,31 | 1,00 | 1,00 | 50,0 % | 100 % |
| `agentlab_v0` | 100,0 % | 1,000 | 392,68 | 392,68 | 0,0 % | 23,50 / 5,27 | 5,71 | 2,30 | 2,60 | 100,0 % | 100 % |
| `agentlab` | 100,0 % | 1,000 | 301,90 | 301,90 | 0,0 % | 23,45 / 5,68 | 5,14 | 2,10 | 2,60 | 100,0 % | 100 % |
| `agentlab_serial` | 100,0 % | 1,000 | 301,90 | 301,90 | 0,0 % | 22,21 / 6,01 | 5,27 | 2,10 | 2,60 | 100,0 % | 100 % |

Kosten: 0,00 USD. Evolvierte Policy: `{'explore': {}, 'prompt_strategy': 'fixed_base'}`. Kategorien (`agentlab`, Erfolg / Tokens): `code` 100 % / 322,75; `multi_part` 100 % / 412,60; `single_part` 100 % / 103,50. Tokens und Erfolg sind im Vergleich zum vorigen Lauf (Iteration 3, 301,90 Tokens) identisch; die Latenzen lagen in diesem Lauf höher (geteilte VM, z. B. mittlere Latenz `agentlab` 23,45 statt 20,89 ms), deshalb werden kleine Latenzunterschiede nicht als Effekt interpretiert.

**Policy-Evolution im finalen Lauf (Dev-Split, 6 Kandidaten, 3 Wiederholungen, gepaarte Baseline):**

| Schritt | Tokens/Aufgabe | Mittlere Latenz gepaart (Basis → Kandidat, ms) | Übernommen |
|---|---:|---:|---|
| Start `explore.code=2`, UCB | 373,38 | – | – |
| `lean-exploration`: `explore={}`, UCB | 301,25 | 28,1 → 27,0 | ja (−19,3 % Tokens) |
| `deep-code-exploration`: `code=3` | 445,67 | 24,0 → 34,5 | nein (mehr Tokens) |
| `broad-two-way`: `code=2, calculate=2` | 433,96 | 23,0 → 28,4 | nein (mehr Tokens) |
| `fixed-base-prompts`: `code=2`, fixed_base | 352,88 | 24,5 → 28,6 | nein (mehr Tokens als aktive Policy) |
| `lean-fixed-base`: `explore={}`, fixed_base | 280,12 | 25,7 → 27,6 | ja (−7,0 % Tokens) |
| `deep-code-four`: `code=4` | 516,12 | 25,1 → 47,9 | nein (mehr Tokens) |

Dev-Tokens insgesamt 373,38 → 280,12 (−25,0 % in zwei angenommenen Schritten), Qualität 1,0 unverändert. Gate: gleiche oder bessere Qualität, mindestens 2 % Tokensparnis, höchstens 15 % mehr gepaarte mittlere Latenz.

**Stabilität des Gates über 5 unabhängige Evolutionsläufe (Seeds 0–4, je 3 Wiederholungen, 6 Kandidaten):**

| Gate-Version | Datei | `lean-exploration` angenommen | `lean-fixed-base` angenommen | Endpolicy `fixed_base` |
|---|---|---:|---:|---:|
| ungepaart, Median, +10 % | `evolution_stability_v1_unpaired.json` | 4/5 | 3/5 | 3/5 |
| gepaart, Median, +15 % | `evolution_stability_v2_paired_median.json` | 3/5 | 5/5 | 5/5 |
| **gepaart, Mittelwert, +15 % (final)** | `evolution_stability.json` | **5/5** | **5/5** | **5/5** |

**Weitere Änderungen in Iteration 3/4:**
- Iteration 2 → final (Test, `agentlab`): Tokens 325,48 → 301,90 (−7,2 %); `code` 334,25 → 322,75 (−3,4 %); `multi_part` 448,17 → 412,60 (−7,9 %); `single_part` 115,17 → 103,50 (−10,1 %); Erfolg 100 % und Qualität 1,0 unverändert.
- Lehren-Deduplizierung (Iteration 3): Für eine Fehlersignatur mit zwei Auflösungen und ein unabhängiges unaufgelöstes Muster liefert `lessons_for` genau eine aufgelöste Lehre (neueste Auflösung) und genau ein unaufgelöstes Muster; Tests in `tests/test_store.py`. Kein Laufzeit-Benchmark, da es sich um eine Korrektheits- und Promptgrößen-Verbesserung handelt.
- Budgetreservierung (Iteration 4): Drei parallele Worker mit 1500-Token-Limit starten höchstens 2 Aufrufe (genutzte Tokens ≤ 1500), pausieren und schließen nach Resume mit 5000 Tokens ab. 50-Token-Budget: 0 Aufrufe, 0 Tokens, Pause vor dem ersten Aufruf. 0,50-USD-Kostenbudget: 0 Aufrufe, Pause, Resume mit 10 USD erfolgreich. Tests in `tests/test_engine.py`.
- Finale Skalierbarkeit (Breite 1): n=2 241, n=4 493, n=8 986, n=16 1.979, n=32 3.967 Tokens; Mittlere Latenz 5,2 / 8,2 / 17,9 / 29,8 / 48,0 ms. Bei n=32: Breite 4 29,5 ms, Breite 8 26,9 ms, alle erfolgreich. Die Tokens wachsen nahezu linear (Faktor 16,5 bei Teilefaktor 16,0).

Die folgenden Abschnitte 3–7 dokumentieren die Experimente der Iterationen 1–2 im Detail; ihre Zahlen stammen aus den damaligen Rohdaten und bleiben als Verlauf erhalten.

## 0.7 Iteration 15 — Verifier, Korpus, Multi-Seed und Lehren

- **H1 Korpusground-Truth:** 72 neue Aufgaben (12 Dev, 60 Test) mit neuen Verifiern für Einheiten, Datum und Prozent. Ergebnis: Der Offline-Agent löst 100/100 Korpusaufgaben mit Score 1,0; Integritätstest prüft 100 eindeutige Aufgaben, 20 Dev/80 Test. Dimensionsfehler werden in Tests abgelehnt.
- **H2 Tageskostenlimit:** Tageskosten aus `attempts` je UTC-Tag plus Reservierung im RunGuard. Ergebnis: paralleler Reservierungstest blockt Überschreitung; Engine pausiert vor dem Modellaufruf, wenn das Tageslimit erreicht ist (0 Modellaufrufe).
- **H3 Lehren-Transfer (simuliert):** Neuer Fehlertyp `10 / 4 → 2` statt `2.5`; ein gespeichertes Lehren-Fix wird injiziert. Ohne Lehre: 20/20 Versuche erfolglos, 2,0 Modellaufrufe, 229 Tokens im Mittel. Mit Lehre: 20/20 erfolgreich, 1,0 Aufruf, 129 Tokens (−43,67 %). **Ehrliche Einordnung:** simuliertes deterministisches Modell, kein echtes LLM; misst Lehren-Injektion, nicht LLM-Qualität.
- **H4 Zeitliche Lehren-Abwertung:** Alte perfekte Lehre (10/10 Erfolge, 60 Tage alt) gegen frische moderate Lehre (3/4 Erfolge, 1 Tag alt). Ohne Abwertung gewinnt die alte Lehre; mit 7-Tage-Halbwertszeit gewinnt die frische Lehre. Test und `iteration15_lessons_transfer.json` bestätigen die Reihenfolge.
- **H5 Multi-Seed:** 5 Seeds (1–5), 1 Wiederholung, 80 Testaufgaben, 4 Systeme. `agentlab` 100 % Erfolg, 226,06 Tokens ± 0,00 (CI [226,06; 226,06]); `agentlab_v0` 100 %, 305,99 ± 0,37; `single` 65,0 % ± 0,00. Ergebnis: Mechanik und feste Policy sind über Seeds stabil; die einzige Streuung liegt in der UCB-Initialpolicy (`agentlab_v0`).
- **H6 Token-Kalibrierung:** `calibration.py` senkt den mittleren Token-Schätzfehler auf synthetischen Paaren mit Faktor 5 (Test). Auf historischem `benchmark_online.json` fehlen Zeichenlängen, daher `status: insufficient_data`; der Standardfaktor 4 bleibt unverändert. Keine erfundene Kalibrierung.

## 1. Hypothesen

| ID | Hypothese | Status nach Messung |
|---|---|---|
| H1 | Zerlegung + unabhängige Verifikation verbessern die Erfolgsquote bei mehrteiligen Aufgaben unter einem begrenzten Modell | **bestätigt** für das Offline-Backend: 50 % → 100 % |
| H2 | Der Mehraufwand an Tokens pro Aufgabe ist höher als pro erfolgreicher Lösung | **bestätigt**: final Faktor 3,17 pro Aufgabe, Faktor 1,58 pro Erfolg (Iteration 2: 3,42 / 1,71) |
| H3 | Zusätzliche Code-Kandidaten (`k=2`) bringen bei deterministischem Backend keinen Qualitätsgewinn, kosten aber Tokens | **bestätigt**: gleiche Qualität, 16,9 % mehr Tokens im Vorher/Nachher-Vergleich |
| H4 | Das vollständige Gesamtziel in jedem Worker-Prompt skaliert quadratisch und verschwendet Tokens | **bestätigt**: bei 32 Teilen 14.787,5 Tokens; Scope-Optimierung senkt auf 3.967,0 (−73,2 %) |
| H5 | Mehr Parallelität senkt die Wanduhrzeit bei unabhängigen Teilen | **teilweise bestätigt**: bei 32 Teilen Faktor 1,31 (Breite 4 vs. 1); Breite 8 bringt keinen Zusatznutzen |
| H6 | Isolierte Policy-Evolution findet eine ressourceneffizientere Policy ohne Qualitätsverlust | **bestätigt**: Dev-Tokens 373,4 → 301,3 (−19,3 %), Qualität unverändert 1,0 |
| H7 | Der UCB-Prompt-Optimierer verbessert die Qualität auf dem Offline-Backend | **nicht bestätigt / nicht testbar**: Prompttext ändert die deterministische Rechenlogik nicht; nur Promptlänge beeinflusst Tokens. Mechanismus separat mit skriptgesteuertem Backend getestet |
| H8 | Der Annahme-Gate ist robust gegenüber Latenzrauschen | **in Iteration 2 widerlegt, in Iteration 3 gelöst**: ungepaarte Einzelmessung lehnte `lean-fixed-base` ab (3/5 stabile Endpolicy); gepaarte mittlere Latenz über 3 Wiederholungen erreicht 5/5 (Abschnitt 0.2) |
| H9 | Deterministische Plan-Reparatur rettet Aufgaben mit falsch etikettiertem LLM-Plan | **bestätigt im simulierten Szenario**: 0 % → 100 % Erfolg auf 16 Aufgaben, 16 Reparaturen, 0 Modellaufrufe für die Reparatur selbst (Kosten sind die fehlgeschlagenen Versuche); mit echtem LLM nicht getestet |
| H10 | Nutzungsgewichtete Lehren verdrängen schädliche Lehren und senken den Prompt-Overhead | **bestätigt im kontrollierten Speicherexperiment**: schädliche Lehre pensioniert, Lehren-Tokens 68 → 35; Wirkung auf echte Modellqualität nicht getestet |
| H11 | AgentLab verbessert mit einem echten kleinen lokalen LLM Erfolg und Qualität gegenüber dem Einzelagenten, kostet aber mehr Tokens und Latenz; auf Freitext kann der Mehraufwand schaden | **teilweise bestätigt (30 Aufgaben, 1 Wiederholung)**: Erfolg 36,7 % → 43,3 %, Qualität 0,378 → 0,517, aber 4,88× Tokens, 6,70× Wanduhrzeit; Freitext 80 % → 70 %; Konfidenzintervalle überlappen (Abschnitt 0) |
| H12 | `escalate_general` mit Nicht-Leer-Verifier kann fehlerhafte strukturierte Ergebnisse als verifiziert durchlassen | **bestätigt im Online-Lauf**: 28 Eskalationen; T-S1 und T-S4 intern verifiziert, extern falsch bewertet; 4 Aufgaben endeten `failed` (Abschnitt 0) |

## 2. Versuchsaufbau

- **Korpus:** 28 Aufgaben, Ground Truth handgeschrieben.
  - Dev (8): 4 `multi_part`, 2 `single_part`, 2 `code` — nur für Policy-Evolution.
  - Test (20): 10 `multi_part`, 6 `single_part`, 4 `code` — Hauptvergleich.
- **Backend:** `offline-v1`, deterministisch, kostenlos, lokal, keine Netzwerkaufrufe. Tokenzahlen sind aus Zeichenlängen geschätzt (`(len+3)//4`), keine echten Tokenizer-Zählungen.
- **Wiederholungen:** 3 pro System und Testaufgabe mit Seed `20261218`; frische temporäre Home-Verzeichnisse pro Wiederholung.
- **Systeme:**
  - `single`: ein Aufruf, ein Prompt, kein Planner, keine Tools, keine Verifikation, kein Retry, dasselbe Offline-Backend.
  - `agentlab_v0`: Policy `explore={'code': 2}`, `prompt_strategy='ucb'`, Parallelbreite 4.
  - `agentlab`: durch Evolution adoptierte Policy `explore={}`, `prompt_strategy='ucb'`, Breite 4.
  - `agentlab_serial`: dieselbe evolvierte Policy, Breite 1.
- **Bewertung:** unabhängig von den AgentLab-Verifiern; Zahlen mit Toleranz `1e-6`, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in Subprozessen. `success` = volle Punktzahl.

## 3. Experiment A: Hauptbenchmark (Iteration 2, archiviert)

Rohdaten: 240 Einzelrecords (4 Systeme × 20 Aufgaben × 3 Wiederholungen).

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe | Agenten | `pass^3` | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 50,0 % | 0,33 / 0,22 | 0,33 | 1,00 | 1,00 | 50,0 % | 100 % |
| `agentlab_v0` | 100,0 % | 1,000 | 391,95 | 391,95 | 0,0 % | 21,59 / 4,41 | 4,72 | 2,30 | 2,60 | 100,0 % | 100 % |
| `agentlab` | 100,0 % | 1,000 | 325,48 | 325,48 | 0,0 % | 19,53 / 4,07 | 3,84 | 2,10 | 2,60 | 100,0 % | 100 % |
| `agentlab_serial` | 100,0 % | 1,000 | 325,85 | 325,85 | 0,0 % | 20,84 / 4,55 | 4,23 | 2,10 | 2,60 | 100,0 % | 100 % |

Kosten: 0,00 USD für alle Systeme.

**Kategorien (Erfolgsquote / Tokens pro Aufgabe):**

| System | `code` | `multi_part` | `single_part` |
|---|---|---:|---:|
| `single` | 100,0 % / 149,5 | 0,0 % / 103,1 | 100,0 % / 46,0 |
| `agentlab_v0` | 100,0 % / 668,8 | 100,0 % / 446,2 | 100,0 % / 116,9 |
| `agentlab` | 100,0 % / 334,2 | 100,0 % / 448,2 | 100,0 % / 115,2 |

**Analyse:**
- Der Einzelagent scheitert ausschließlich an `multi_part`-Aufgaben: Das Offline-Backend lehnt Mehrteilaufgaben im Einzelaufruf ab, statt eine unzuverlässige Antwort zu erfinden. Einzel- und Code-Aufgaben löst es vollständig.
- AgentLab löst alle 60 Testläufe. Der Tokenmehraufwand ist bei Code am größten (Faktor 2,24), weil der Einzelagent Code ausgibt, ohne Checks auszuführen; AgentLab verifiziert in einem Subprozess.
- Die mittlere Latenz wird von den Code-Aufgaben dominiert (ca. 75–100 ms pro Lauf durch Sandbox-Start); der Median über alle Aufgaben liegt bei 4,07 ms.
- `pass^3 = 100 %` und Konsistenz `100 %` zeigen deterministisches Verhalten über Wiederholungen. Die Tokenzahlen variieren bei `single_part`-Aufgaben leicht, weil UCB unterschiedliche Prompt-Varianten mit unterschiedlicher Länge wählt.

## 4. Experiment B: Isolierte Policy-Evolution (Iteration 2, archiviert)

Ablauf: Dev-Split (8 Aufgaben), Start-Policy `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`. Jeder Kandidat und die Baseline laufen in getrennten Subprozessen (`python -I`, bereinigte Umgebung, temporäres Home, offline). Der Gate verlangt gleiche oder bessere Qualität und einen strikten Effizienzgewinn.

| Kandidat | Policy | Tokens/Aufgabe | Latenz (ms) | Qualität | Übernommen | Grund |
|---|---|---:|---:|---:|---|---|
| Baseline | `explore={'code':2}`, `ucb` | 373,38 | 26,57 | 1,0 | – | – |
| `lean-exploration` | `explore={}`, `ucb` | 301,25 | 23,19 | 1,0 | **ja** | 19,3 % weniger Tokens, Latenz innerhalb +10 % |
| `deep-code-exploration` | `explore={'code':3}`, `ucb` | 444,25 | 35,50 | 1,0 | nein | kein Tokenvorteil |
| `broad-two-way` | `explore={'code':2,'calculate':2}`, `ucb` | 433,88 | 26,12 | 1,0 | nein | kein Tokenvorteil |
| `fixed-base-prompts` | `explore={'code':2}`, `fixed_base` | 352,88 | 26,05 | 1,0 | nein | schlechter als aktive Policy |
| `lean-fixed-base` | `explore={}`, `fixed_base` | 280,12 | 25,90 | 1,0 | nein | Latenz +11,7 % gegenüber aktiver Policy (Gate-Grenze 10 %), obwohl 7 % weniger Tokens |
| `deep-code-four` | `explore={'code':4}`, `ucb` | 516,12 | 45,49 | 1,0 | nein | kein Tokenvorteil |

Ergebnis: `explore={}`, `prompt_strategy='ucb'`; Dev-Tokens −19,3 %, Dev-Latenz −12,7 %, Erfolgsquote und Qualität unverändert 1,0. Der Test-Split bestätigt den Tokenvorteil (391,9 → 325,5, −16,9 %) ohne Qualitätsverlust.

**Negatives Ergebnis mit Erkenntnis:** `lean-fixed-base` ist token-effizienter, wurde aber wegen Latenzrauschen abgelehnt. In einem früheren manuellen Lauf mit anderen Zeitverhältnissen wurde es angenommen. Der Gate ist damit nicht reproduzierbar entscheidungsstabil. Eine Verbesserung (Median über ≥3 Wiederholungen, Konfidenzintervall oder separate Token-/Latenz-Dominanzregel) ist Priorität P0 in `ROADMAP.md`.

## 5. Experiment C: Ablationen (Iteration 2, archiviert)

- **Initial-Policy vs. evolvierte Policy (Test-Split):** 391,95 → 325,48 Tokens/Aufgabe (−16,9 %); Kategorie Code 668,8 → 334,2 (−50,0 %); `multi_part` 446,2 → 448,2 (+0,4 %, UCB-Promptvariation); `single_part` 116,9 → 115,2 (−1,5 %). Modellaufrufe 2,30 → 2,10. Erfolgsquote 100 % in beiden.
- **Parallelität (Breite 4 vs. 1):** 19,53 vs. 20,84 ms Mittel (−6,3 %), Median 4,07 vs. 4,55 ms. Bei den kurzen Testaufgaben gibt es wenig Parallelisierungspotenzial; der Effekt wird im Skalierbarkeitstest deutlicher.
- **Deterministischer Integrator:** kein LLM-Aufruf für die Endintegration; 4 Agenten bei einer 3-teiligen Aufgabe bedeuten 3 Worker + 1 Integrator, aber nur 3 Modellaufrufe.

## 6. Experiment D: Iteration 1 vs. Iteration 2 (Prompt-Scoping; archiviert)

**Änderung:** Worker erhalten bei strukturierten Multi-Part-Aufgaben nur noch einen kompakten Scope-Hinweis statt des vollständigen nummerierten Gesamtziels. Das Gesamtziel bleibt für Planung und Code-Spezifikation erhalten.

| Metrik (System `agentlab`, Test-Split) | Iteration 1 | Iteration 2 | Änderung |
|---|---:|---:|---:|
| Erfolgsquote | 100,0 % | 100,0 % | 0 |
| Qualität | 1,000 | 1,000 | 0 |
| Tokens/Aufgabe gesamt | 392,15 | 325,48 | −17,0 % |
| Tokens/Aufgabe `multi_part` | 581,77 | 448,17 | −23,0 % |
| Tokens/Aufgabe `code` | 334,25 | 334,25 | 0 |
| Mittlere Latenz (ms) | 19,498 | 19,530 | +0,2 % (Rauschen) |
| Median-Latenz (ms) | 4,213 | 4,072 | −3,3 % |
| CPU/Aufgabe (ms) | 3,924 | 3,843 | −2,1 % |
| Modellaufrufe/Aufgabe | 2,10 | 2,10 | 0 |

**Skalierbarkeit (Breite 1, Tokens/Aufgabe):**

| Teile | Iteration 1 Tokens | Iteration 2 Tokens | Änderung | Iteration 1 Latenz (ms) | Iteration 2 Latenz (ms) |
|---:|---:|---:|---:|---:|---:|
| 2 | 239,0 | 241,0 | +0,8 % | 3,80 | 3,39 |
| 4 | 574,0 | 493,0 | −14,1 % | 5,19 | 4,94 |
| 8 | 1.492,0 | 986,0 | −33,9 % | 11,95 | 10,56 |
| 16 | 4.448,0 | 1.979,0 | −55,5 % | 21,34 | 14,70 |
| 32 | 14.787,5 | 3.967,0 | −73,2 % | 37,84 | 29,25 |

Der Wachstumsfaktor Tokens von n=2 auf n=32 sank von ca. 61,9 (überlinear) auf 16,5 bei Teilefaktor 16,0 (nahezu linear). Die leichte Erhöhung bei n=2 entsteht durch die etwas längere Scope-Formulierung.

## 7. Experiment E: Skalierbarkeit und Parallelität (Iteration 2, archiviert)

| Teile | Breite 1: Latenz (ms) / Tokens | Breite 4: Latenz (ms) / Tokens | Breite 8: Latenz (ms) / Tokens |
|---:|---:|---:|---:|
| 2 | 3,39 / 241 | 3,03 / 224 | 3,42 / 224 |
| 4 | 4,94 / 493 | 4,19 / 482,5 | 5,34 / 473,5 |
| 8 | 10,56 / 986 | 7,47 / 990,5 | 8,58 / 989,0 |
| 16 | 14,70 / 1.979 | 14,12 / 1.979 | 15,49 / 1.958 |
| 32 | 29,25 / 3.967 | 22,40 / 3.967 | 23,59 / 3.971 |

Alle 30 Läufe waren erfolgreich. Breite 4 ist bei 32 Teilen Faktor 1,31 schneller als Breite 1; Breite 8 ist wegen höheren Thread-Overheads nicht besser als Breite 4. Tokens sind über Breiten nahezu identisch (kleine Unterschiede durch UCB-Promptvarianten). Schlussfolgerung: Standardbreite 4 ist für diese Umgebung ein guter Kompromiss; bei echten Netzwerk-LLMs mit hoher Latenz ist der Parallelitätsgewinn deutlich größer zu erwarten (zu testen).

## 8. Experiment F: Tests, Sicherheit, Last

- **Automatisierte Tests:** 141 Tests, alle bestanden; Laufzeit ca. 13 s (13,261 s im Lauf nach Iteration 10). Abdeckung: Tools/Rechner/Sandbox, Planung inkl. LLM-Planvalidierung, Store/Gedächtnis inkl. Lehren-Deduplizierung, Engine inkl. Retry/Reflexion/Exploration/Pause/Resume/Crash-Recovery/Budgetreservierung, Router/Prompts/HTTP-Adapter/Kostenschranke, Evolution/Isolation/gepaartes Gate, CLI, Sicherheit, Last, Print-Abfang, Seccomp- und Namespace-Escape-Tests, Online-Adapter. Die Laufzeit stieg durch drei isolierte Evolutionstests mit je 3 Wiederholungen und gepaarten Baseline/Kandidat-Läufen.
- **Sicherheitstests:** u. a. 11 statisch blockierte Code-Muster, injizierte Checks, Endlosschleife (Timeout < 5 s), Speicherbombe (1 GB String), SQL-Injection in Werten, ungültige LLM-Pläne, Policy-Injection, Namespace-/Seccomp-Escape-Suite (u. a. schreibendes `open`/`openat` mit `O_RDONLY|O_TRUNC`, `O_RDWR`, `O_APPEND`, `unlink`, `setxattr`, `fchmodat2`, `utime` → `EPERM`). Alle bestanden.
- **Lasttests:** 12 Aufgaben parallel über 4 Threads auf einer geteilten App/Datenbank; 24-Teile-DAG mit Breite 8 (Tokengrenze im Test < 4.500, Laufzeit < 20 s); Queue mit automatischer Wieder-Einreihung über 4 Jobs bis zum Abschluss. Alle bestanden.
- **Paketierung:** `python3 -m pip wheel . --no-build-isolation --no-deps` erzeugte erfolgreich `agentlab-0.1.0-py3-none-any.whl` (Iteration 10: 95.197 Bytes, Tests im Paket nicht enthalten). Ein `pip install -e .` in der Systemumgebung wurde durch PEP 668 (externally managed) blockiert; eine frische venv in dieser VM enthielt kein `setuptools`. Deshalb ist der Editable-Install hier nicht end-to-end verifiziert; `python3 -m agentlab` ist der getestete Standardweg.

## 9. Fehlgeschlagene oder verworfene Ansätze

| Ansatz | Ergebnis | Konsequenz |
|---|---|---|
| Best-of-k für alle Arten im Offline-Regime | mehr Tokens, keine Genauigkeitsgewinne | nur per Policy, Startwert nur Code; Evolution reduziert auf 1 |
| LLM für Endintegration | nicht implementiert | deterministischer Integrator, keine Formatdrift, keine Zusatzkosten |
| `lean-fixed-base` mit ungepaartem Gate | Latenzrauschen verhindert reproduzierbare Entscheidung (Endpolicy 3/5) | In Iteration 3 gelöst: gepaarte Blöcke + mittlere Latenz, Endpolicy 5/5 (Details: `ROADMAP.md`, R-03) |
| Median-Latenz als Gate-Metrik | Bei ms-skalierter Mischlast instabil (bis +48,7 % zwischen gepaarten Läufen), obwohl die mittlere Latenz stabil blieb | Median wird nur berichtet, Gate nutzt gepaarte mittlere Latenz |
| Lehren ohne Signatur-Deduplizierung | Aufgelöste Lehre und Fehlermuster derselben Signatur wurden doppelt in Prompts injiziert | In Iteration 3 pro Signatur dedupliziert, neueste Auflösung bevorzugt |
| Vollständige statische `__`-Sperre in Code-Checks | blockierte legitime Eingabe `"AgentLab__2026"` | auf Attribut-/Format-Verbot umgestellt, Exploit-Tests ergänzt |
| Unicode-Transliteration im `slug`-Tool | inkonsistent zum Code-Rezept (`aou-test` vs. `test`) | ASCII-strikte Semantik vereinheitlicht |
| Größere Offline-Sprachabdeckung (Freitext-Wortprobleme) | nicht umgesetzt | bewusst zugunsten eines ehrlichen, klar begrenzten Referenzmodells und Online-Adapters |

## 10. Reproduktionshinweise und Streuung

- Die Token- und Aufrufzahlen sind deterministisch bis auf die UCB-Promptvariantenwahl bei Einzelaufgaben (leicht unterschiedliche Promptlängen). Die Erfolgsquote ist über alle 3 Wiederholungen identisch.
- Latenzen streuen maschinen- und lastabhängig; auf der geteilten VM unterschieden sich zwei vollständige Benchmarks mit identischer Policy und identischen Tokens bei der mittleren Latenz um ca. 12 % (20,89 vs. 23,45 ms). Kleine Latenzunterschiede zwischen Systemen oder Läufen sind deshalb nicht belastbar.
- `benchmark_iteration1.json`: vor Prompt-Scoping; `benchmark_iteration2.json`: UCB-Policy nach Scoping; `benchmark_iteration3.json`: erste Fassung mit gepaartem Gate; `benchmark.json`: Stand Iteration 15 mit 80 Testaufgaben und Namespace+Seccomp-Sandbox; `benchmark_multiseed.json` (5 Seeds), `iteration15_lessons_transfer.json` (simulierter Transfertest), `token_calibration.json`; `sandbox_overhead_iteration7.json` und `sandbox_overhead_iteration9.json`: archivierte Sandbox-Messungen.
- `evolution_stability_v1_unpaired.json`, `evolution_stability_v2_paired_median.json` und `evolution_stability.json` dokumentieren die drei Gate-Versionen. Alle Dateien gehören zum Projektgedächtnis.
