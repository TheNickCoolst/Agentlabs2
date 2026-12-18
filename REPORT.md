# AgentLab — Abschlussbericht

**Version:** 0.1.0  
**Datum:** 18. Dezember 2026  
**Arbeitsstand:** Branch `freebuff/bf7df2327b0d6c551b520f81`  
**Quellcode-Anlage:** [SOURCE_CODE.md](SOURCE_CODE.md) (vollständig, automatisch erzeugt, mit SHA-256-Prüfsummen)

---

## 1. Executive Summary

AgentLab ist ein lauffähiges Multi-Agenten-System in Python, das Aufgaben zerlegt, dynamisch spezialisierte Agenten erzeugt, mehrere Lösungswege prüft, Fehler mit Verifier-Feedback behebt, Erfahrungen dauerhaft in SQLite speichert und seine Policy in isolierten Subprozessen anhand reproduzierbarer Benchmarks verbessert. Es benötigt nur die Python-Standardbibliothek (≥ 3.10) und nutzt standardmäßig ein kostenloses, lokales, deterministisches Offline-Referenzmodell.

**Gemessene Ergebnisse (Test-Split, 20 Aufgaben, 3 Wiederholungen, Seed 20261218, Offline-Backend):**

- **Erfolgsquote:** AgentLab **100,0 %** (60/60 Läufe) gegenüber Einzelagent **50,0 %** (30/60). Der Einzelagent scheitert ausschließlich an den 10 mehrteiligen Aufgaben.
- **Ressourcen:** 325,48 Tokens/Aufgabe (geschätzt) gegenüber 95,25 beim Einzelagenten (Faktor 3,42), aber nur 325,48 gegenüber 190,50 Tokens pro erfolgreicher Lösung (Faktor 1,71). Kosten: 0 USD.
- **Selbstoptimierung:** Isolierte Policy-Evolution senkte die Dev-Tokens um 19,3 % (373,38 → 301,25) bei gleicher Qualität; auf dem Test-Split sanken die Tokens von 391,95 (Initial-Policy) auf 325,48 (−16,9 %).
- **Iteration 2 (Prompt-Scoping):** −23,0 % Tokens bei `multi_part` (581,77 → 448,17) und −73,2 % bei 32 Teilen (14.787,5 → 3.967,0) bei unveränderter Erfolgsquote.
- **Tests:** 100/100 automatisierte Tests bestanden (Unit, Integration, Sicherheit, Last, CLI, Evolution), Laufzeit ca. 5,4–5,6 s.
- **Wheel-Build:** erfolgreich (`agentlab-0.1.0-py3-none-any.whl`).

**Zentrale Ehrlichkeitseinschränkung:** Das Offline-Backend versteht dokumentierte strukturierte Operationen und bekannte Code-Rezepte. Der Benchmark misst die Orchestrierungsmechanik, nicht die Überlegenheit von Multi-Agenten mit Frontier-LLMs. Es wurde kein Benchmark mit einem echten LLM oder API-Schlüssel ausgeführt; der Online-Adapter ist nur gegen einen lokalen Test-HTTP-Server geprüft.

---

## 2. Auftrag, Umfang und Leitprinzipien

Der Auftrag verlangte ein innovatives, leistungsfähiges, selbstoptimierendes Multi-Agenten-System mit eigenständiger Zerlegung, dynamischer Agentenkoordination, parallelen Lösungswegen, Ergebnisvergleich, Fehlerbehebung, dauerhaftem Gedächtnis, Lernen aus Fehlern, messbarer Prompt-Optimierung, dynamischer Modellwahl, Ressourcenminimierung, Langläufer-Fähigkeit, Fortsetzbarkeit, isolierter Komponentenverbesserung und reproduzierbaren Benchmarks.

Umgesetzt wurde der Auftrag als **verifizierbare Orchestrierungsschicht** mit diesen Leitprinzipien:

1. **Kontrolle außen, Kreativität innen:** deterministische äußere Schleife; Modellaufrufe dürfen stochastisch sein.
2. **Unabhängige Verifikation:** kein Agent bewertet seine eigene Lösung; strukturierte Aufgaben werden deterministisch nachgerechnet, Code wird in einer Prozess-Sandbox getestet.
3. **Fehler als Trainingsdaten:** stabile Fehlersignaturen, Reflexionen und Fix-Hinweise fließen in spätere Prompts.
4. **Standardmäßig kostenlos und lokal:** keine API-Schlüssel, keine Netzwerkabhängigkeit im Standardbetrieb; kostenpflichtige Modelle sind budgetgesperrt.
5. **Isolation vor Selbstveränderung:** Policy-Kandidaten laufen in frischen Subprozessen mit bereinigter Umgebung; nur gemessene Verbesserungen werden übernommen.
6. **Keine erfundenen Ergebnisse:** Alle Zahlen stammen aus gespeicherten Rohdaten; Forschungsliteratur ist als solche zitiert.

Die vollständige Anforderungs-Matrix steht in [MISSION.md](MISSION.md).

---

## 3. Recherche: Stand, Schwächen, Konsequenzen

Die Recherche ist ausführlich in [KNOWLEDGE.md](KNOWLEDGE.md) mit 35 Primärquellen dokumentiert. Kurzfassung:

| System/Arbeit | Kern | Berichtete Schwäche | Konsequenz für AgentLab |
|---|---|---|---|
| AutoGen | Konversations-Multi-Agenten | API-/Debugging-Grenzen, teure Gruppenchats; Repository 2026 archiviert | kein freier Mehrparteienchat; expliziter DAG |
| CrewAI | Rollen-Crews + deterministische Flows | wenig unabhängige Evidenz; Delegation erzeugt Kontextkosten | Ablauf deterministisch, Rollen klein |
| LangGraph | Graph mit Checkpointer | Checkpoints an Super-Step-Grenzen; Seiteneffekte bei Retry | Speicherung nach jedem Teilschritt/Versuch |
| MetaGPT / ChatDev | SOP-/Rollen-Dialoge | hohe Tokens (MetaGPT 31.255 vs. ChatDev 19.292), Fehlerpropagation, Proxy-Evaluation | strukturierte Artefakte statt Dialog |
| OpenHands / SWE-agent | Code-Agenten mit Sandbox/ACI | hohe Laufkosten (OpenHands ca. 6.900 USD pro SWE-bench-Lauf), Interface-Fragilität | feste Tools, getrennte Verifikation, Budget-Guard |
| AFlow / DSPy | Workflow-/Prompt-Optimierung | Suchkosten, Overfitting, Metrikabhängigkeit | kleine Kandidatenbibliothek, konservativer Gate, getrennter Test-Split |
| Reflexion / Voyager | Selbstreflexion, Skill-Bibliothek | Selbstbewertung unzuverlässig, Kontextkontamination | deterministische Verifier, begrenzte Lehren |
| Agentless | feste Pipeline | starke, billige Baseline (32 % SWE-bench Lite für Ø 0,70 USD) | Einzelagent-Baseline im Benchmark |
| Mixture-of-Agents | Proposer/Aggregator | teuer, präferenzbasierte Evaluation | Mehrheitsvotum nur unter verifizierten Kandidaten |
| MAST („Why Do Multi-Agent LLM Systems Fail?“, NeurIPS 2025) | 14 Fehlermodi in 3 Kategorien | kein universell besseres Design; Fehlerklassen verschieben sich | Fehler als Signaturen, explizite Prüfung, Budgets |

**Übertragene Erkenntnis:** Der größte Hebel liegt nicht in mehr Agenten oder längeren Dialogen, sondern in klarer Kontrolle, unabhängiger Verifikation, Budgetierung, Persistenz und ehrlicher Evaluation. AgentLab ist entsprechend um diese fünf Punkte herum gebaut.

---

## 4. Architektur und Implementierung

Vollständige Beschreibung: [ARCHITECTURE.md](ARCHITECTURE.md).

```text
Ziel → Planner (strukturiert | LLM-JSON, validiert) → DAG
     → Engine (Budget-Guard, Ready-Set, parallele Batches, Checkpoints)
     → Worker (AgentFactory, Prompt-UCB, Best-of-k, ModelRouter)
     → Verifier (Neuberechnung | AST-Sandbox) → Feedback/Reflexion oder Erfolg
     → deterministischer Integrator (part1=… | part2=…)
     → SQLite (Tasks, Subtasks, Attempts, Events, Memory, Stats, Experiments, Jobs)
     → optional: Queue-Wiederaufnahme, isolierte Policy-Evolution
```

**Kernmodule (alle im Paket `agentlab/`):**

| Modul | Aufgabe |
|---|---|
| `planner.py` | strukturierte Zerlegung, Code-Checks, LLM-Planvalidierung (Kahn-Zyklusprüfung, Erreichbarkeit, Limits), deterministische Komposition |
| `agents.py` | `AgentFactory`, `Worker` mit parallelen Kandidaten, Verifier-Retries, Reflexion, Mehrheitsvotum |
| `verification.py` | unabhängige Prüfer je Art; Code-Sandbox-Aufruf |
| `tools.py` | sicherer AST-Rechner, Textstatistik/-transformation, Datensatzmetriken, Logikparser, Code-Sandbox, geprüfte Code-Rezepte |
| `router.py` / `models.py` | Modellwahl nach Qualität/Kosten/Latenz/Erfahrung; Offline-Backend; OpenAI-kompatibler HTTP-Adapter |
| `prompts.py` | Rollenprompts, vier Varianten, UCB1, feste Basisvariante |
| `store.py` / `memory.py` | SQLite-Schema, Fehlersignaturen, Reflexionen, Wissen, Statistik, Experimente, Job-Queue |
| `engine.py` / `budget.py` | DAG-Schleife, Pause/Resume, Crash-Recovery, Budgets |
| `evolve.py` / `sandbox_worker.py` | isolierte Policy-Evaluation, Annahme-Gate, Hill-Climbing |
| `corpus.py` / `benchmarks.py` / `reporting.py` | 28 Aufgaben, Einzelagent-Baseline, Bewertung, Kennzahlen, Skalierbarkeit, automatischer Bericht |
| `cli.py` / `app.py` | Kommandozeile und Fassade |

**Sicherheitsdesign:** AST-Allowlist für Code und Checks, Verbote für private Attribute, Dunder-Namen, `eval/exec/open`, `format`/`format_map`, nicht freigegebene Importe; Subprozess mit `-I -S`, bereinigtem Environment, temporärem Verzeichnis, CPU-/Speicher-/Datei-/Deskriptorlimits. Das ist **keine** Container-Isolation; Grenzen sind in [ARCHITECTURE.md](ARCHITECTURE.md) und [ERRORS.md](ERRORS.md) dokumentiert.

**Fortsetzbarkeit:** Step-/Zeit-/Token-/Kosten-/Agentenbudgets; `resume` setzt `running`/`failed` auf `pending`, lässt `done` unangetastet, rekonstruiert Nutzung aus `attempts`. Queue reiht bei Step-/Zeitpausen automatisch einen Resume-Job ein, bei Budgetpausen nicht (verhindert Endlosschleifen).

**Isolierte Selbstoptimierung:** Kandidaten-Policies (nur validierte Daten: `explore`-Map und `prompt_strategy`) laufen in `python -I` mit minimaler Umgebung ohne API-Schlüssel und temporärem Home. Annahme-Gate: keine schlechtere Qualität; bei gleicher Qualität ≥ 1 % weniger Tokens und ≤ 10 % mehr Latenz; bei Qualitätsgewinn ≤ 25 % mehr Tokens. Die Verbesserung betrifft Policy-Komponenten, nicht beliebigen Quellcode.

---

## 5. Installation und Benutzung

### 5.1 Voraussetzungen

- Python ≥ 3.10 (getestet mit 3.12.3)
- Keine externen Laufzeitabhängigkeiten
- Optional für echte Modelle: OpenAI-kompatibler HTTP-Endpunkt (z. B. lokales Ollama)

### 5.2 Start ohne Installation (getesteter Standardweg)

```bash
python3 -m agentlab init
python3 -m agentlab run "What is (13 + 7) * 5 - 12 / 4?"
python3 -m unittest discover -s tests
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
```

### 5.3 Installation in einer virtuellen Umgebung

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
agentlab --help
```

**Status dieser Prüfung:** In der Entwicklungs-VM blockierte PEP 668 ein `pip install -e .` in der Systemumgebung; eine frische venv enthielt kein `setuptools`. Es wurde kein `--break-system-packages` verwendet. Stattdessen wurde der Wheel-Build erfolgreich verifiziert:

```bash
python3 -m pip wheel . --no-build-isolation --no-deps -w dist/
# agentlab-0.1.0-py3-none-any.whl, 65.286 Bytes
```

Die Editable-Installation ist daher hier nicht end-to-end verifiziert; `python3 -m agentlab` und die Testsuite sind es.

### 5.4 Wichtige Befehle

```text
agentlab run "<ziel>" [--max-steps N --max-tokens N --max-cost-usd X --max-seconds S
                       --max-agents N --max-parallel N --max-attempts N --planner auto|structured|llm]
agentlab resume <task_id> [Budget-Overrides]
agentlab status [task_id] [--json]
agentlab trace <task_id> [--json]
agentlab knowledge add <kind> <key> <content> | list | search <query>
agentlab memory errors|reflections|lessons [kind] | prompts [--role R] | models
agentlab queue add --goal "<ziel>" | --resume-task <id>
agentlab queue work --limit N [--max-steps 1]
agentlab evolve [--candidates N --seed S --split dev --out DATEI]
agentlab benchmark [--repeats 3 --seed 20261218 --out ... --md BENCHMARKS.md]
agentlab stress [--parts 2,4,8,16,32 --parallel 1,4,8 --repeats 2]
agentlab policy show|reset
agentlab init
```

Global: `--home <verzeichnis>` vor dem Unterbefehl oder `AGENTLAB_HOME`; Standard `~/.agentlab`.

**Exit-Codes von `run`/`resume`:** 0 = abgeschlossen, 2 = pausiert (Checkpoint gespeichert), 1 = Fehler.

### 5.5 Echtes Modell anbinden (optional)

```bash
export AGENTLAB_BASE_URL="http://127.0.0.1:11434/v1"
export AGENTLAB_MODEL="<installiertes Modell>"
export AGENTLAB_API_KEY=""               # optional, wird nicht geloggt
export AGENTLAB_LOCAL=1
# optional: AGENTLAB_MODEL_QUALITY, AGENTLAB_MODEL_LATENCY_MS,
# AGENTLAB_PROMPT_COST_PER_1K, AGENTLAB_COMPLETION_COST_PER_1K, AGENTLAB_MODEL_TIMEOUT_S
python3 -m agentlab run "<aufgabe>"
```

Bei `--max-cost-usd 0` (Standard) blockiert der Router kostenpflichtige Modelle. Für gehostete Modelle müssen Preise und ein Kostenbudget gesetzt werden. Der Adapter wurde gegen einen lokalen Test-HTTP-Server geprüft, nicht gegen ein echtes LLM.

---

## 6. Tests und Qualitätssicherung

**Befehl:** `python3 -m unittest discover -s tests`  
**Ergebnis:** `Ran 100 tests in 5.606s — OK` (letzter Lauf; frühere Läufe ca. 5,4 s).

| Testdatei | Schwerpunkt | Inhalt (Auszug) |
|---|---|---|
| `test_tools.py` | Unit/Sicherheit | exakte Arithmetik, Funktionslimits, Text/Datensatz/Logik, Sandbox-Rezepte, partielle Code-Checks, 9 Angriffsmuster, injizierte Checks, Timeout, Laufzeitfehler |
| `test_planner.py` | Unit | Multi-Part-, Einzel- und Code-Pläne, Validierungsfehler inkl. Zyklus, LLM-JSON-Parsing, Fencing, ID-Bereinigung, Komposition |
| `test_store.py` | Unit/Integration | Tasks, Subtasks, Attempt-Nutzung nach Resume, Events, Prompt-/Modellstatistik, Fehlergedächtnis, Wissen, Experimente, Jobs, SQL-Injection-Inertheit |
| `test_engine.py` | Integration | End-to-End offline, Planung mit skriptgesteuertem LLM, ungültiger Plan-Fallback, Pause/Resume (Schritte, Tokens, Agenten), Crash-Recovery, Retry mit Feedback, dauerhafte Lehren, Exploration, Votum, Scope-Prompts |
| `test_prompts_router.py` | Unit/Integration | UCB-Exploration/Exploit, feste Basis, Router-Budgetfilter, `requires_general`, adaptive Modellwahl, Fallback, HTTP-Adapter (Erfolg + 503) |
| `test_evolve.py` | Integration | Policy-Validierung, Gate-Fälle, isolierte Subprozess-Evaluation, Adoption, Persistenz |
| `test_benchmarks.py` | Unit/Integration | Ground-Truth-Vergleich, Teilpunkte, Korpusintegrität, Einzelagent, Systemläufe, Kennzahlen, kleine Skalierbarkeit |
| `test_security.py` | Sicherheit | 11 blockierte Code-Muster, Speicherbombe, injizierte Checks, Plan-Injection, Policy-Injection, Prompt-Härtung |
| `test_load.py` | Last | 12 Aufgaben über 4 Threads auf geteilter App/DB, 24-Teile-DAG mit Breite 8 inkl. linearer Tokengrenze |
| `test_cli.py` | Integration | Run/Status/Trace/JSON, Pause/Resume, Queue-Auto-Fortsetzung über 4 Jobs, Knowledge/Memory/Policy/Init, Fehlerfälle |

**Gefundene und behobene Fehler:** Die erste Testrunde deckte 16 Probleme auf, darunter zwei echte Logikfehler (Zyklen wurden bei reiner Erreichbarkeitsprüfung übersehen; Blattberechnung im LLM-Planer invertiert). Alle Ursachen und Behebungen sind in [ERRORS.md](ERRORS.md) protokolliert (E-01 bis E-15). Die Sicherheits- und Lasttests sind keine vollständige formale Verifikation, sondern gezielte Regressionstests.

**Nicht verifiziert:** echtes LLM, Container-Escape-Tests, Multi-Prozess-Schreibbetrieb auf einer DB, statistische Signifikanz, Editable-Installation in dieser VM.

---

## 7. Experimente und tatsächliche Benchmark-Ergebnisse

Vollständige Methodik, Tabellen und Diskussion: [BENCHMARKS.md](BENCHMARKS.md), [EXPERIMENTS.md](EXPERIMENTS.md). Rohdaten: [benchmark.json](benchmarks/results/benchmark.json) (240 Records), [benchmark_iteration1.json](benchmarks/results/benchmark_iteration1.json).

### 7.1 Versuchsaufbau

- **Korpus:** 28 Aufgaben mit handgeschriebener Ground Truth: 14 `multi_part`, 8 `single_part`, 6 `code`. Dev-Split 8 Aufgaben (nur Evolution), Test-Split 20 Aufgaben (Hauptvergleich).
- **Backend:** `offline-v1`, deterministisch, lokal, kostenlos; Tokenzahlen aus Zeichenlängen geschätzt; keine echten LLM-Aufrufe.
- **Bewertung:** unabhängig von AgentLab-Verifiern; Zahlen mit Toleranz 1e-6, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in Subprozessen. `success` = volle Punktzahl.
- **Wiederholungen:** 3 je System/Aufgabe, Seed 20261218, frische temporäre Homes.
- **Systeme:** `single` (ein Aufruf, kein Planner/Tool/Retry), `agentlab_v0` (Initial-Policy `explore.code=2`, UCB, Breite 4), `agentlab` (evolvierte Policy `explore={}`, UCB, Breite 4), `agentlab_serial` (dieselbe evolvierte Policy, Breite 1).

### 7.2 Hauptergebnisse (finaler Lauf)

| System | Erfolg | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel / Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | Agenten/Aufgabe | `pass^3` | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50,0 % | 0,500 | 95,25 | 190,50 | 50,0 % | 0,33 / 0,22 | 0,33 | 1,00 | 1,00 | 50,0 % | 100 % |
| `agentlab_v0` | 100,0 % | 1,000 | 391,95 | 391,95 | 0,0 % | 21,59 / 4,41 | 4,72 | 2,30 | 2,60 | 100,0 % | 100 % |
| `agentlab` | 100,0 % | 1,000 | 325,48 | 325,48 | 0,0 % | 19,53 / 4,07 | 3,84 | 2,10 | 2,60 | 100,0 % | 100 % |
| `agentlab_serial` | 100,0 % | 1,000 | 325,85 | 325,85 | 0,0 % | 20,84 / 4,55 | 4,23 | 2,10 | 2,60 | 100,0 % | 100 % |

Kosten: 0,00 USD. **Kategorien (Erfolg / Tokens pro Aufgabe):**

| System | `code` | `multi_part` | `single_part` |
|---|---|---:|---:|
| `single` | 100,0 % / 149,5 | 0,0 % / 103,1 | 100,0 % / 46,0 |
| `agentlab_v0` | 100,0 % / 668,8 | 100,0 % / 446,2 | 100,0 % / 116,9 |
| `agentlab` | 100,0 % / 334,2 | 100,0 % / 448,2 | 100,0 % / 115,2 |

**Deutung:** Der Unterschied entsteht bei mehrteiligen Aufgaben: Der Einzelagent kann sie mit dem begrenzten Offline-Backend nicht zuverlässig in einem Durchgang lösen und lehnt sie ab; AgentLab zerlegt sie, verifiziert jeden Teil und integriert deterministisch. Bei Einzel- und Code-Aufgaben sind beide erfolgreich; AgentLab zahlt dort Tokens für Verifikation und Orchestrierung. Die mittlere Latenz wird von Code-Sandbox-Läufen dominiert (ca. 75–100 ms); der Median liegt bei 4,07 ms. Der Vergleich ist **kein** Nachweis für die Überlegenheit von Multi-Agenten mit starken LLMs.

### 7.3 Isolierte Policy-Evolution

Dev-Split, Start-Policy `explore={'code':2}`, UCB. Jeder Kandidat lief in einem isolierten Subprozess. 6 Kandidaten, 1 Adoption:

| Kandidat | Tokens/Aufgabe | Latenz (ms) | Qualität | Übernommen |
|---|---:|---:|---:|---|
| Baseline `explore={'code':2}`, UCB | 373,38 | 26,57 | 1,0 | – |
| `lean-exploration`: `explore={}`, UCB | 301,25 | 23,19 | 1,0 | **ja** (−19,3 % Tokens) |
| `deep-code-exploration`: `code=3` | 444,25 | 35,50 | 1,0 | nein |
| `broad-two-way`: `code=2, calculate=2` | 433,88 | 26,12 | 1,0 | nein |
| `fixed-base-prompts`: `code=2`, fixed_base | 352,88 | 26,05 | 1,0 | nein |
| `lean-fixed-base`: `explore={}`, fixed_base | 280,12 | 25,90 | 1,0 | nein (Latenz +11,7 % > Gate 10 %) |
| `deep-code-four`: `code=4` | 516,12 | 45,49 | 1,0 | nein |

**Negative Erkenntnis:** `lean-fixed-base` war tokenärmer als die adoptierte Policy, wurde aber wegen Latenzrauschen abgelehnt; in einem früheren manuellen Lauf wurde es angenommen. Der Gate ist entscheidungsinstabil bei Einzelmessungen (R-03).

### 7.4 Ablationen und Iterationen

- **Initial-Policy vs. evolvierte Policy (Test):** Tokens 391,95 → 325,48 (−16,9 %); Code 668,8 → 334,2 (−50 %); Erfolgsquote konstant 100 %; Modellaufrufe 2,30 → 2,10.
- **Iteration 1 → Iteration 2 (Prompt-Scoping):** Gesamt-Tokens 392,15 → 325,48 (−17,0 %); `multi_part` 581,77 → 448,17 (−23,0 %); Code unverändert 334,25; mittlere Latenz 19,50 → 19,53 ms (Rauschen), Median 4,21 → 4,07 ms; CPU/Aufgabe 3,92 → 3,84 ms.
- **Skalierbarkeit (Breite 1, Tokens):** n=2: 239,0 → 241,0; n=4: 574,0 → 493,0; n=8: 1.492,0 → 986,0; n=16: 4.448,0 → 1.979,0; n=32: 14.787,5 → 3.967,0 (−73,2 %). Wachstumsfaktor n=2→32: 61,9 (überlinear) → 16,5 bei Teilefaktor 16,0 (nahezu linear).
- **Parallelität (n=32, final):** Breite 1: 29,25 ms; Breite 4: 22,40 ms (Faktor 1,31); Breite 8: 23,59 ms. Alle 30 Skalierungsläufe erfolgreich. Der Gewinn ist wegen schnellem Offline-Backend, SQLite-Schreibvorgängen und GIL begrenzt; bei echten LLMs mit hoher Netzwerklatenz ist mit größerem Effekt zu rechnen (ungetestet).

### 7.5 Zuverlässigkeit

- AgentLab: `pass^3 = 100 %`, Konsistenz 100 % über drei Wiederholungen; 0 Fehlerläufe.
- Einzelagent: 50 % `pass^3`, Konsistenz 100 % (scheitert deterministisch an allen Multi-Part-Aufgaben).
- Crash-Recovery, Pause/Resume mit Schritt-, Token- und Agentenbudget, Queue-Auto-Fortsetzung und parallele Threads sind durch Tests abgedeckt.

---

## 8. Fehleranalyse und bekannte Schwachstellen

**Während der Entwicklung gefunden und behoben:** 15 protokollierte Punkte in [ERRORS.md](ERRORS.md), darunter Zyklusprüfung, Blattberechnung im LLM-Planer, Prompt-Formatierung, CLI-Argumentfehler, zu strenge Sandbox-Regel, inkonsistente Slug-Semantik, falsche Testannahmen, HTTP-Socket-Leak, Planlimit für breite DAGs und das UCB-Testverhalten.

**Bekannte Schwachstellen (offen):**

1. **Kein echter LLM-Nachweis:** Online-Adapter nur mit Testserver geprüft; alle Benchmarkzahlen gelten für das Offline-Referenzmodell. `general`-Aufgaben haben nur eine Nicht-Leer-Verifikation.
2. **Keine Container-Sandbox:** Prozessisolation und AST-Allowlist sind keine vollständige Sicherheitsgrenze für feindlichen Modellcode.
3. **Latenzrauschen im Evolutions-Gate:** Einzelmessungen mit 8 Dev-Aufgaben können zu falschen Ablehnungen führen (`lean-fixed-base`).
4. **Kleine Stichprobe:** 20 Testaufgaben, 3 Wiederholungen; keine Konfidenzintervalle oder Signifikanztests.
5. **Budgetgrenzen sind weich:** Laufende Aufrufe werden nicht abgebrochen; parallele Batches können das Tokenlimit geringfügig überschreiten.
6. **Latenzvergleich verzerrt:** Mittlere Latenz wird von Code-Sandbox-Läufen dominiert; Einzelagent führt keine Checks aus. Median und Kategorien sind aussagekräftiger.
7. **Gedächtnis nicht optimal verdichtet:** `lessons_for` kann aufgelöste Lehre und Fehlermuster derselben Signatur doppelt liefern; max. drei Einträge begrenzen den Overhead.
8. **Ein-Prozess-Annahme:** SQLite/Locking ist für viele Threads in einem Prozess getestet, nicht für mehrere schreibende Prozesse.
9. **Paketierung:** Wheel-Build verifiziert; Editable-Install in dieser VM nicht end-to-end geprüft.
10. **Selbstoptimierung begrenzt:** Verbessert werden Policy-Daten (Exploration, Prompt-Strategie), nicht Quellcode oder Planungsalgorithmen. Die Kandidatenbibliothek ist klein und offline-spezifisch.

---

## 9. Empfehlungen für die weitere Entwicklung

Priorisierte Roadmap mit Akzeptanzkriterien: [ROADMAP.md](ROADMAP.md). Kurzfassung:

1. **R-01:** Mit einem echten lokalen LLM (z. B. Ollama) auf einer erweiterten Aufgabenmenge evaluieren; echte Usage-Tokens und Kosten messen; Single-Agent vs. AgentLab unter gleichem Budget vergleichen.
2. **R-02:** Code-Ausführung in einen Container mit read-only Dateisystem, ohne Netzwerk und mit Seccomp-Profil verlagern.
3. **R-03:** Evolutions-Gate auf Mehrfachwiederholungen/Median umstellen und Entscheidungsstabilität über 5 Läufe nachweisen.
4. **R-04:** Korpus auf ≥ 100 leakage-geprüfte Aufgaben erweitern, Konfidenzintervalle und mehrere Seeds berichten.
5. **R-05/R-06:** UCB-Prompt-Optimierung und Gedächtnisrelevanz mit stochastischen Modellen messen; Lehren deduplizieren und nach Nutzen gewichten.
6. **R-07/R-08:** Hierarchische Replanung bei Teilschrittfehlern und Multi-Prozess-Fähigkeit mit Leases/Idempotenz.
7. **R-10/R-11:** Exakte Budgetreservierung und eine isolierte Patch-Pipeline für Quellcode-Verbesserungen mit Tests und Freigabe.

---

## 10. Checkpoint und Fortsetzung

- **Repository:** `main`-Basis, Arbeitsbranch `freebuff/bf7df2327b0d6c551b520f81`; Zwischenstände per Git. Kein Push in ein Remote wurde durchgeführt.
- **Fortsetzungsanleitung:** [PROGRESS.md](PROGRESS.md) (Abschnitt „Wiederaufnahme nach Unterbrechung“), [ROADMAP.md](ROADMAP.md) („Checkpoint-Anweisungen“).
- **Keine laufenden Prozesse/Jobs** im Projekt-Home; Benchmarks nutzten temporäre Verzeichnisse.
- **Reproduktion des finalen Stands:**

```bash
python3 -m unittest discover -s tests
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
python3 scripts/build_report.py   # erzeugt SOURCE_CODE.md neu
```

- **Falls die Umgebung zeitlich begrenzt ist:** Die Gedächtnisdateien (`MISSION.md`, `ARCHITECTURE.md`, `PROGRESS.md`, `EXPERIMENTS.md`, `BENCHMARKS.md`, `KNOWLEDGE.md`, `ERRORS.md`, `ROADMAP.md`) plus Git-Historie und Rohdaten genügen zur Wiederaufnahme ohne Wissensverlust. Bei pausierten AgentLab-Aufgaben: `agentlab status`, dann `agentlab resume <id> --max-steps 20`; bei Budgetpausen Limit erhöhen.

---

## 11. Artefakte und Quellcode

**Automatisch erzeugte Quellcode-Anlage:** [SOURCE_CODE.md](SOURCE_CODE.md) enthält den **gesamten** Quelltext von `agentlab/`, `tests/`, `scripts/build_report.py`, `pyproject.toml` und `README.md` mit Dateiübersicht, Zeilenzahl und SHA-256-Prüfsummen. Sie wird mit `python3 scripts/build_report.py` aus den Dateien erzeugt; es gibt keine manuellen Auslassungen.

| Artefakt | Pfad |
|---|---|
| Paket | `agentlab/` (21 Module) |
| Tests | `tests/` (10 Dateien, 100 Tests) |
| Build-/Report-Skript | `scripts/build_report.py` |
| Finaler Benchmark (JSON, 240 Records) | `benchmarks/results/benchmark.json` |
| Iteration-1-Archiv (JSON) | `benchmarks/results/benchmark_iteration1.json` |
| Benchmark-Bericht | `BENCHMARKS.md` |
| Mission / Architektur | `MISSION.md`, `ARCHITECTURE.md` |
| Fortschritt / Experimente | `PROGRESS.md`, `EXPERIMENTS.md` |
| Wissen / Fehler / Roadmap | `KNOWLEDGE.md`, `ERRORS.md`, `ROADMAP.md` |
| Einführung | `README.md` |
| Lizenz | `LICENSE` (MIT) |

**Schlussbemerkung:** AgentLab liefert einen belastbaren, getesteten und messbar verbesserten Kern für verifizierte Multi-Agenten-Koordination. Der größte offene Wert liegt in der Validierung mit echten LLMs und gehärteter Isolation; beides ist klar priorisiert und nicht durch Behauptungen ersetzt.
