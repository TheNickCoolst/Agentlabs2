# BENCHMARKS

Dieser Bericht wird automatisch aus einem reproduzierbaren Benchmark-Lauf erzeugt (`python3 -m agentlab benchmark`). Alle Zahlen stammen aus den Rohdaten; nichts ist manuell eingetragen.

## 1. Methodik

- **Backend:** `offline-v1 deterministic reference model (free, local, no network)`.
- **Datensatz:** `test`-Split mit 80 Aufgaben, 3 Wiederholungen, Seed `20261218`.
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
| `single` | 65.0% | 0.650 | 76.5 | 117.65 | 35.0% | 0.1 | 0.0 | 0.1 | 1.00 | 1.00 | 65.0% | 100.0% |
| `agentlab_v0` | 100.0% | 1.000 | 306.0 | 306.03 | 0.0% | 5.2 | 1.2 | 1.9 | 1.86 | 2.01 | 100.0% | 100.0% |
| `agentlab` | 100.0% | 1.000 | 226.1 | 226.06 | 0.0% | 5.3 | 1.2 | 1.6 | 1.66 | 2.01 | 100.0% | 100.0% |
| `agentlab_serial` | 100.0% | 1.000 | 226.1 | 226.06 | 0.0% | 6.6 | 1.5 | 2.0 | 1.66 | 2.01 | 100.0% | 100.0% |

95%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples): `single`: Erfolg 53.8%–75.0%, Tokens/Aufgabe 68.6–85.9; `agentlab_v0`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 261.7–353.7; `agentlab`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 198.2–256.5; `agentlab_serial`: Erfolg 100.0%–100.0%, Tokens/Aufgabe 198.2–256.5.

Hinweis: Die mittlere Latenz wird bei Code-Aufgaben von der Sandbox-Verifikation dominiert (separater Python-Subprozess je Code-Kandidat); der Median zeigt die typische Latenz der übrigen Aufgaben. Der Einzelagent führt keine Code-Checks aus.

### Vergleich zum Einzelagenten

- `agentlab_v0`: +35.0 Prozentpunkte Erfolgsquote; Faktor 4.00 Tokens/Aufgabe; Faktor 79.38 Latenz/Aufgabe.
- `agentlab`: +35.0 Prozentpunkte Erfolgsquote; Faktor 2.96 Tokens/Aufgabe; Faktor 79.70 Latenz/Aufgabe.
- `agentlab_serial`: +35.0 Prozentpunkte Erfolgsquote; Faktor 2.96 Tokens/Aufgabe; Faktor 99.79 Latenz/Aufgabe.

### Ergebnisse nach Aufgabenkategorie (Erfolgsquote / Tokens pro Aufgabe)

| System | code | datetime | multi_part | percent | single_part | units |
|---|---|---|---|---|---|---|
| `single` | 100.0% / 139.6 | 100.0% / 39.0 | 0.0% / 87.1 | 100.0% / 37.2 | 100.0% / 43.1 | 100.0% / 35.5 |
| `agentlab_v0` | 100.0% / 608.4 | 100.0% / 107.1 | 100.0% / 391.0 | 100.0% / 104.3 | 100.0% / 107.8 | 100.0% / 98.6 |
| `agentlab` | 100.0% / 292.7 | 100.0% / 95.8 | 100.0% / 357.5 | 100.0% / 92.5 | 100.0% / 96.7 | 100.0% / 86.8 |
| `agentlab_serial` | 100.0% / 292.7 | 100.0% / 95.8 | 100.0% / 357.5 | 100.0% / 92.5 | 100.0% / 96.7 | 100.0% / 86.8 |

## 3. Selbstoptimierung (isolierte Policy-Evolution)

- Entwicklungs-Split: `dev`, Seed `20261218`, 6 Kandidaten, 3 Wiederholungen pro Kandidat.
- Start-Policy: `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`.
- Aktive Policy nach Evolution: `{'explore': {}, 'prompt_strategy': 'fixed_base'}`.
- Entwicklungs-Metriken: Erfolgsquote 100.0% → 100.0%; Qualität 1.000 → 1.000; Tokens/Aufgabe 309.6 → 229.3; Latenz/Aufgabe (Mittel) 5.3 → 5.4 ms; Median 1.5 → 1.5 ms.
- Isolation: subprocess with -I, sanitized environment (no API keys), fresh temporary cwd/HOME, offline backend only; not an OS container. Latency gate uses paired, alternating baseline/candidate blocks inside one worker process..

| Experiment | Kandidat-Policy | Übernommen | Begründung | Qualität Basis→Kandidat | Tokens/Aufgabe Basis→Kandidat | Mittlere Latenz gepaart (ms) |
|---|---|---:|---|---|---|---:|
| `lean-exploration` | `{'explore': {}, 'prompt_strategy': 'ucb'}` | ja | adopted: same quality, 19.6% fewer tokens, mean latency within +15% | 1.0 | 248.62 | 5.3 → 5.0 |
| `deep-code-exploration` | `{'explore': {'code': 3}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -48.7% below the 2% threshold | 1.0 | 369.92 | 5.0 → 5.5 |
| `broad-two-way` | `{'explore': {'calculate': 2, 'code': 2}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -37.1% below the 2% threshold | 1.0 | 339.67 | 5.0 → 5.4 |
| `fixed-base-prompts` | `{'explore': {'code': 2}, 'prompt_strategy': 'fixed_base'}` | nein | rejected: token savings -17.6% below the 2% threshold | 1.0 | 291.35 | 5.8 → 6.0 |
| `lean-fixed-base` | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | ja | adopted: same quality, 7.8% fewer tokens, mean latency within +15% | 1.0 | 229.35 | 5.4 → 5.4 |
| `deep-code-four` | `{'explore': {'code': 4}, 'prompt_strategy': 'ucb'}` | nein | rejected: token savings -88.0% below the 2% threshold | 1.0 | 431.13 | 5.1 → 5.7 |

Der Annahme-Gate ist konservativ: keine Verschlechterung von Erfolgsquote oder Qualität; bei gleicher Qualität sind mindestens 2% weniger Tokens und höchstens 15% mehr mittlere Latenz nötig; ein Qualitätsgewinn darf höchstens 25% mehr Tokens und 25% mehr mittlere Latenz kosten. Die Latenz wird gepaart gemessen: Baseline und Kandidat laufen abwechselnd in Blöcken innerhalb desselben isolierten Worker-Prozesses. Der Median erwies sich bei dieser ms-skalierten Mischlast als zu rauschanfällig; er wird weiterhin berichtet.

## 4. Ablationen

- **Initial-Policy vs. evolvierte Policy:** Tokens/Aufgabe 306.0 → 226.1; Erfolgsquote 100.0% → 100.0%. Die Exploration von Code-Kandidaten wurde anhand gemessener Dev-Ergebnisse reduziert.
- **Parallelität (Breite 4 vs. 1):** mittlere Latenz/Aufgabe 5.3 ms vs. 6.6 ms (Faktor 1.25); Tokens und Erfolgsquote sind identisch, weil die Policy dieselbe ist.
- **Mehraufwand gegenüber Einzelagent:** `agentlab` nutzt im Mittel 1.66 Modellaufrufe und 2.01 Agenten pro Aufgabe.

## 5. Skalierbarkeit

Synthetische Multi-Part-Aufgaben mit `n` unabhängigen Rechen-Teilschritten (Offline-Backend, frische Datenbank pro Lauf, Seed wie Hauptlauf).

| Parallelität | Teile | Erfolgsquote | Mittlere Latenz (ms) | Tokens/Aufgabe |
|---:|---:|---:|---:|---:|
| 1 | 2 | 100.0% | 1.6 | 241.0 |
| 1 | 4 | 100.0% | 2.8 | 493.0 |
| 1 | 8 | 100.0% | 3.2 | 986.0 |
| 1 | 16 | 100.0% | 6.4 | 1979.0 |
| 1 | 32 | 100.0% | 11.3 | 3967.0 |
| 4 | 2 | 100.0% | 1.4 | 224.0 |
| 4 | 4 | 100.0% | 2.1 | 456.5 |
| 4 | 8 | 100.0% | 3.1 | 983.0 |
| 4 | 16 | 100.0% | 5.6 | 1984.5 |
| 4 | 32 | 100.0% | 10.3 | 3968.0 |
| 8 | 2 | 100.0% | 1.5 | 224.0 |
| 8 | 4 | 100.0% | 2.6 | 465.0 |
| 8 | 8 | 100.0% | 4.2 | 981.5 |
| 8 | 16 | 100.0% | 7.8 | 1980.0 |
| 8 | 32 | 100.0% | 12.5 | 3958.0 |

Beobachtung Tokens: Von n=2 auf n=32 steigen die Tokens/Aufgabe um Faktor 16.5, der Teilefaktor ist 16.0 (nahezu linear). Die Scope-Optimierung aus Iteration 2 begrenzt den Worker-Prompt auf die eigene Teilaufgabe; das Gesamtziel bleibt nur für Planung und Code-Spezifikation erhalten.
Beobachtung Latenz: Bei n=32 ist Breite 4 mit 10.3 ms gegenüber Breite 8 mit 12.5 ms um Faktor 1.22 schneller. Der Gewinn ist begrenzt, weil das Offline-Backend extrem schnell ist und SQLite-Schreibvorgänge sowie der Python-GIL die Parallelität einschränken.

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
