# BENCHMARKS

Dieser Bericht wird automatisch aus einem reproduzierbaren Benchmark-Lauf erzeugt (`python3 -m agentlab benchmark`). Alle Zahlen stammen aus den Rohdaten; nichts ist manuell eingetragen.

## 1. Methodik

- **Backend:** `offline-v1 deterministic reference model (free, local, no network)`.
- **Datensatz:** `test`-Split mit 20 Aufgaben, 3 Wiederholungen, Seed `20261218`.
- **Bewertung:** unabhängige, deterministische Ground-Truth-Prüfung (Zahlen mit Toleranz 1e-6, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in isolierten Subprozessen). Teilpunkte gibt es für korrekte Teile bzw. bestandene Code-Checks; `success` verlangt volle Punktzahl.
- **Tokens:** für das Offline-Backend aus Prompt- und Antwortlänge geschätzt (ca. 4 Zeichen/Token). **Kosten:** 0 USD, da ausschließlich lokale Ressourcen genutzt werden. **Latenz:** Wanduhrzeit pro Aufgabe auf dieser Maschine; **CPU:** Prozess-CPU-Zeit pro Aufgabe.
- **Fehlerquote:** Anteil der Läufe, die nicht mit Status `completed` enden.
- **Sandbox:** Code-Checks laufen mit AST-Allowlist und Ressourcenlimits in der Code-Sandbox; wenn verfügbar, in unprivilegierten Namespaces mit Seccomp-BPF, sonst in der Prozess-Sandbox (Steuerung `AGENTLAB_SANDBOX_ISOLATION`).
- **Systeme:**
  - `single` (single, parallel=1): Single-pass baseline: one model call, no planner, no verification, no retry.
  - `agentlab_v0` (agentlab, parallel=4, Policy `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`): AgentLab with initial policy: code exploration k=2, parallel width 4.
  - `agentlab` (agentlab, parallel=4, Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`): AgentLab with the policy adopted by isolated evolution.
  - `agentlab_serial` (agentlab, parallel=1, Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`): Ablation: same evolved policy, but max_parallel=1.

> **Gültigkeit der Aussage:** Das Offline-Backend ist ein deterministisches Referenzmodell für dokumentierte strukturierte Operationen und Code-Rezepte. Der Benchmark misst die Orchestrierungsmechanik (Zerlegung, Verifikation, Fehlerbehandlung, Budgetierung, Nebenläufigkeit, Lernen). Er misst **nicht** die Fähigkeit eines Frontier-LLMs. Ein Einzelagent mit starkem LLM kann viele dieser Aufgaben ebenfalls lösen; die Aussage lautet nicht, dass Multi-Agenten allgemein besser als Einzelagenten sind.

## 2. Gesamtergebnisse

| System | Erfolgsquote | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel (ms) | Latenz Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | Agents/Aufgabe | pass^k | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50.0% | 0.500 | 95.2 | 190.50 | 50.0% | 0.2 | 0.1 | 0.2 | 1.00 | 1.00 | 50.0% | 100.0% |
| `agentlab_v0` | 100.0% | 1.000 | 393.5 | 393.52 | 0.0% | 21.4 | 3.7 | 4.2 | 2.30 | 2.60 | 100.0% | 100.0% |
| `agentlab` | 100.0% | 1.000 | 301.9 | 301.90 | 0.0% | 18.3 | 3.6 | 3.5 | 2.10 | 2.60 | 100.0% | 100.0% |
| `agentlab_serial` | 100.0% | 1.000 | 301.9 | 301.90 | 0.0% | 17.9 | 3.1 | 3.2 | 2.10 | 2.60 | 100.0% | 100.0% |

95%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples): `single`: Erfolg 30.0%–70.0%, Tokens/Aufgabe 78.6–111.9; `agentlab_v0`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 297.8–484.4; `agentlab`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 239.8–361.6; `agentlab_serial`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 239.8–361.6.

Hinweis: Die mittlere Latenz wird bei Code-Aufgaben von der Sandbox-Verifikation dominiert (separater Python-Subprozess je Code-Kandidat); der Median zeigt die typische Latenz der übrigen Aufgaben. Der Einzelagent führt keine Code-Checks aus.

### Vergleich zum Einzelagenten

- `agentlab_v0`: +50.0 Prozentpunkte Erfolgsquote; Faktor 4.13 Tokens/Aufgabe; Faktor 124.95 Latenz/Aufgabe.
- `agentlab`: +50.0 Prozentpunkte Erfolgsquote; Faktor 3.17 Tokens/Aufgabe; Faktor 107.09 Latenz/Aufgabe.
- `agentlab_serial`: +50.0 Prozentpunkte Erfolgsquote; Faktor 3.17 Tokens/Aufgabe; Faktor 104.69 Latenz/Aufgabe.

### Ergebnisse nach Aufgabenkategorie (Erfolgsquote / Tokens pro Aufgabe)

| System | code | multi_part | single_part |
|---|---|---|---|
| `single` | 100.0% / 149.5 | 0.0% / 103.1 | 100.0% / 46.0 |
| `agentlab_v0` | 100.0% / 668.8 | 100.0% / 451.0 | 100.0% / 114.2 |
| `agentlab` | 100.0% / 322.8 | 100.0% / 412.6 | 100.0% / 103.5 |
| `agentlab_serial` | 100.0% / 322.8 | 100.0% / 412.6 | 100.0% / 103.5 |

## 3. Selbstoptimierung (isolierte Policy-Evolution)

- Entwicklungs-Split: `dev`, Seed `20261218`, 6 Kandidaten, 3 Wiederholungen pro Kandidat.
- Start-Policy: `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`.
- Aktive Policy nach Evolution: `{'explore': {}, 'prompt_strategy': 'fixed_base'}`.
- Entwicklungs-Metriken: Erfolgsquote 100.0% → 100.0%; Qualität 1.000 → 1.000; Tokens/Aufgabe 373.4 → 280.1; Latenz/Aufgabe (Mittel) 28.4 → 24.6 ms; Median 4.2 → 4.7 ms.
- Isolation: subprocess with -I, sanitized environment (no API keys), fresh temporary cwd/HOME, offline backend only; not an OS container. Latency gate uses paired, alternating baseline/candidate blocks inside one worker process..

| Experiment | Kandidat-Policy | Übernommen | Begründung | Qualität Basis→Kandidat | Tokens/Aufgabe Basis→Kandidat | Mittlere Latenz gepaart (ms) |
|---|---|---:|---|---|---|---:|
| `lean-exploration` | `{'explore': {}, 'prompt_strategy': 'ucb'}` | ja | adopted: same quality, 19.3% fewer tokens, mean latency within +15% | 1.0 | 301.25 | 29.5 → 26.3 |
| `deep-code-exploration` | `{'explore': {'code': 3}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -47.7% below the 2% threshold | 1.0 | 444.96 | 26.0 → 33.9 |
| `broad-two-way` | `{'explore': {'calculate': 2, 'code': 2}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -44.0% below the 2% threshold | 1.0 | 433.92 | 23.6 → 29.0 |
| `fixed-base-prompts` | `{'explore': {'code': 2}, 'prompt_strategy': 'fixed_base'}` | nein | rejected: token savings -17.1% below the 2% threshold | 1.0 | 352.88 | 22.4 → 26.9 |
| `lean-fixed-base` | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | ja | adopted: same quality, 7.0% fewer tokens, mean latency within +15% | 1.0 | 280.12 | 24.1 → 24.6 |
| `deep-code-four` | `{'explore': {'code': 4}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -84.2% below the 2% threshold | 1.0 | 516.12 | 25.8 → 33.4 |

Der Annahme-Gate ist konservativ: keine Verschlechterung von Erfolgsquote oder Qualität; bei gleicher Qualität sind mindestens 2% weniger Tokens und höchstens 15% mehr mittlere Latenz nötig; ein Qualitätsgewinn darf höchstens 25% mehr Tokens und 25% mehr mittlere Latenz kosten. Die Latenz wird gepaart gemessen: Baseline und Kandidat laufen abwechselnd in Blöcken innerhalb desselben isolierten Worker-Prozesses. Der Median erwies sich bei dieser ms-skalierten Mischlast als zu rauschanfällig; er wird weiterhin berichtet.

## 4. Ablationen

- **Initial-Policy vs. evolvierte Policy:** Tokens/Aufgabe 393.5 → 301.9; Erfolgsquote 100.0% → 100.0%. Die Exploration von Code-Kandidaten wurde anhand gemessener Dev-Ergebnisse reduziert.
- **Parallelität (Breite 4 vs. 1):** mittlere Latenz/Aufgabe 18.3 ms vs. 17.9 ms (Faktor 0.98); Tokens und Erfolgsquote sind identisch, weil die Policy dieselbe ist.
- **Mehraufwand gegenüber Einzelagent:** `agentlab` nutzt im Mittel 2.10 Modellaufrufe und 2.60 Agenten pro Aufgabe.

## 5. Skalierbarkeit

Synthetische Multi-Part-Aufgaben mit `n` unabhängigen Rechen-Teilschritten (Offline-Backend, frische Datenbank pro Lauf, Seed wie Hauptlauf).

| Parallelität | Teile | Erfolgsquote | Mittlere Latenz (ms) | Tokens/Aufgabe |
|---:|---:|---:|---:|---:|
| 1 | 2 | 100.0% | 3.4 | 241.0 |
| 1 | 4 | 100.0% | 4.1 | 493.0 |
| 1 | 8 | 100.0% | 6.6 | 986.0 |
| 1 | 16 | 100.0% | 12.8 | 1979.0 |
| 1 | 32 | 100.0% | 19.1 | 3967.0 |
| 4 | 2 | 100.0% | 2.9 | 224.0 |
| 4 | 4 | 100.0% | 5.2 | 456.5 |
| 4 | 8 | 100.0% | 6.6 | 974.5 |
| 4 | 16 | 100.0% | 12.7 | 1974.0 |
| 4 | 32 | 100.0% | 22.6 | 3963.0 |
| 8 | 2 | 100.0% | 2.8 | 224.0 |
| 8 | 4 | 100.0% | 4.1 | 456.5 |
| 8 | 8 | 100.0% | 7.3 | 990.0 |
| 8 | 16 | 100.0% | 12.1 | 2000.5 |
| 8 | 32 | 100.0% | 22.6 | 3966.5 |

Beobachtung Tokens: Von n=2 auf n=32 steigen die Tokens/Aufgabe um Faktor 16.5, der Teilefaktor ist 16.0 (nahezu linear). Die Scope-Optimierung aus Iteration 2 begrenzt den Worker-Prompt auf die eigene Teilaufgabe; das Gesamtziel bleibt nur für Planung und Code-Spezifikation erhalten.
Beobachtung Latenz: Bei n=32 ist Breite 1 mit 19.1 ms gegenüber Breite 4 mit 22.6 ms um Faktor 1.19 schneller. Der Gewinn ist begrenzt, weil das Offline-Backend extrem schnell ist und SQLite-Schreibvorgänge sowie der Python-GIL die Parallelität einschränken.

## 6. Rohdaten und Reproduktion

- Vollständige Einzelaufzeichnungen: `benchmarks/results/benchmark.json`.
- Reproduktion: `python3 -m agentlab benchmark --repeats 3 --seed 20261218 --out benchmarks/results/benchmark.json --md BENCHMARKS.md`.
- Jeder Lauf nutzt frische temporäre Home-Verzeichnisse; Gesprächsspuren und Speicherinhalte der Benchmark-Läufe werden nicht dauerhaft abgelegt.

## 7. Grenzen der Aussage

- Offline backend solves documented structured operations and code recipes.
- Results validate orchestration mechanics, not frontier-LLM quality.
- Wall-clock values are machine-dependent; tokens and call counts are deterministic.
- Kein Benchmark wurde mit einem externen LLM-API-Schlüssel ausgeführt; Online-Adapter sind vorhanden, aber hier nicht gemessen.
- Die Stichprobe ist klein (20 Testaufgaben, 3 Wiederholungen). Unterschiede von einem Prozentpunkt sind nicht statistisch belastbar.
