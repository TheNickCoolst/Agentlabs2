# BENCHMARKS

Dieser Bericht wird automatisch aus einem reproduzierbaren Benchmark-Lauf erzeugt (`python3 -m agentlab benchmark`). Alle Zahlen stammen aus den Rohdaten; nichts ist manuell eingetragen.

## 1. Methodik

- **Backend:** `offline-v1 deterministic reference model (free, local, no network)`.
- **Datensatz:** `test`-Split mit 20 Aufgaben, 3 Wiederholungen, Seed `20261218`.
- **Bewertung:** unabhängige, deterministische Ground-Truth-Prüfung (Zahlen mit Toleranz 1e-6, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in isolierten Subprozessen). Teilpunkte gibt es für korrekte Teile bzw. bestandene Code-Checks; `success` verlangt volle Punktzahl.
- **Tokens:** für das Offline-Backend aus Prompt- und Antwortlänge geschätzt (ca. 4 Zeichen/Token). **Kosten:** 0 USD, da ausschließlich lokale Ressourcen genutzt werden. **Latenz:** Wanduhrzeit pro Aufgabe auf dieser Maschine; **CPU:** Prozess-CPU-Zeit pro Aufgabe.
- **Fehlerquote:** Anteil der Läufe, die nicht mit Status `completed` enden.
- **Systeme:**
  - `single` (single, parallel=1): Single-pass baseline: one model call, no planner, no verification, no retry.
  - `agentlab_v0` (agentlab, parallel=4, Policy `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`): AgentLab with initial policy: code exploration k=2, parallel width 4.
  - `agentlab` (agentlab, parallel=4, Policy `{'explore': {}, 'prompt_strategy': 'ucb'}`): AgentLab with the policy adopted by isolated evolution.
  - `agentlab_serial` (agentlab, parallel=1, Policy `{'explore': {}, 'prompt_strategy': 'ucb'}`): Ablation: same evolved policy, but max_parallel=1.

> **Gültigkeit der Aussage:** Das Offline-Backend ist ein deterministisches Referenzmodell für dokumentierte strukturierte Operationen und Code-Rezepte. Der Benchmark misst die Orchestrierungsmechanik (Zerlegung, Verifikation, Fehlerbehandlung, Budgetierung, Nebenläufigkeit, Lernen). Er misst **nicht** die Fähigkeit eines Frontier-LLMs. Ein Einzelagent mit starkem LLM kann viele dieser Aufgaben ebenfalls lösen; die Aussage lautet nicht, dass Multi-Agenten allgemein besser als Einzelagenten sind.

## 2. Gesamtergebnisse

| System | Erfolgsquote | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | Latenz Mittel (ms) | Latenz Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | Agents/Aufgabe | pass^k | Konsistenz |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 50.0% | 0.500 | 95.2 | 190.50 | 50.0% | 0.3 | 0.2 | 0.3 | 1.00 | 1.00 | 50.0% | 100.0% |
| `agentlab_v0` | 100.0% | 1.000 | 391.9 | 391.95 | 0.0% | 21.6 | 4.4 | 4.7 | 2.30 | 2.60 | 100.0% | 100.0% |
| `agentlab` | 100.0% | 1.000 | 325.5 | 325.48 | 0.0% | 19.5 | 4.1 | 3.8 | 2.10 | 2.60 | 100.0% | 100.0% |
| `agentlab_serial` | 100.0% | 1.000 | 325.9 | 325.85 | 0.0% | 20.8 | 4.5 | 4.2 | 2.10 | 2.60 | 100.0% | 100.0% |

Hinweis: Die mittlere Latenz wird bei Code-Aufgaben von der Sandbox-Verifikation dominiert (separater Python-Subprozess je Code-Kandidat); der Median zeigt die typische Latenz der übrigen Aufgaben. Der Einzelagent führt keine Code-Checks aus.

### Vergleich zum Einzelagenten

- `agentlab_v0`: +50.0 Prozentpunkte Erfolgsquote; Faktor 4.11 Tokens/Aufgabe; Faktor 65.63 Latenz/Aufgabe.
- `agentlab`: +50.0 Prozentpunkte Erfolgsquote; Faktor 3.42 Tokens/Aufgabe; Faktor 59.36 Latenz/Aufgabe.
- `agentlab_serial`: +50.0 Prozentpunkte Erfolgsquote; Faktor 3.42 Tokens/Aufgabe; Faktor 63.35 Latenz/Aufgabe.

### Ergebnisse nach Aufgabenkategorie (Erfolgsquote / Tokens pro Aufgabe)

| System | code | multi_part | single_part |
|---|---|---|---|
| `single` | 100.0% / 149.5 | 0.0% / 103.1 | 100.0% / 46.0 |
| `agentlab_v0` | 100.0% / 668.8 | 100.0% / 446.2 | 100.0% / 116.9 |
| `agentlab` | 100.0% / 334.2 | 100.0% / 448.2 | 100.0% / 115.2 |
| `agentlab_serial` | 100.0% / 334.2 | 100.0% / 449.1 | 100.0% / 114.8 |

## 3. Selbstoptimierung (isolierte Policy-Evolution)

- Entwicklungs-Split: `dev`, Seed `20261218`, 6 Kandidaten.
- Start-Policy: `{'explore': {'code': 2}, 'prompt_strategy': 'ucb'}`.
- Aktive Policy nach Evolution: `{'explore': {}, 'prompt_strategy': 'ucb'}`.
- Entwicklungs-Metriken: Erfolgsquote 100.0% → 100.0%; Qualität 1.000 → 1.000; Tokens/Aufgabe 373.4 → 301.2; Latenz/Aufgabe 26.6 → 23.2 ms.
- Isolation: subprocess with -I, sanitized environment (no API keys), fresh temporary cwd/HOME, offline backend only; not an OS container.

| Experiment | Kandidat-Policy | Übernommen | Begründung | Qualität Basis→Kandidat | Tokens/Aufgabe Basis→Kandidat |
|---|---|---:|---|---|---|
| `lean-exploration` | `{'explore': {}, 'prompt_strategy': 'ucb'}` | ja | adopted: same quality, 19.3% fewer tokens, latency within +10% | 1.0 | 301.25 |
| `deep-code-exploration` | `{'explore': {'code': 3}, 'prompt_strategy': 'ucb'}` | nein | rejected: quality equal and no strict token reduction with acceptable latency | 1.0 | 444.25 |
| `broad-two-way` | `{'explore': {'calculate': 2, 'code': 2}, 'prompt_strategy': 'ucb'}` | nein | rejected: quality equal and no strict token reduction with acceptable latency | 1.0 | 433.88 |
| `fixed-base-prompts` | `{'explore': {'code': 2}, 'prompt_strategy': 'fixed_base'}` | nein | rejected: quality equal and no strict token reduction with acceptable latency | 1.0 | 352.88 |
| `lean-fixed-base` | `{'explore': {}, 'prompt_strategy': 'fixed_base'}` | nein | rejected: quality equal and no strict token reduction with acceptable latency | 1.0 | 280.12 |
| `deep-code-four` | `{'explore': {'code': 4}, 'prompt_strategy': 'ucb'}` | nein | rejected: quality equal and no strict token reduction with acceptable latency | 1.0 | 516.12 |

Der Annahme-Gate ist konservativ: keine Verschlechterung von Erfolgsquote oder Qualität; bei gleicher Qualität sind mindestens 1% weniger Tokens und höchstens 10% mehr Latenz nötig; ein Qualitätsgewinn darf höchstens 25% mehr Tokens kosten.

## 4. Ablationen

- **Initial-Policy vs. evolvierte Policy:** Tokens/Aufgabe 391.9 → 325.5; Erfolgsquote 100.0% → 100.0%. Die Exploration von Code-Kandidaten wurde anhand gemessener Dev-Ergebnisse reduziert.
- **Parallelität (Breite 4 vs. 1):** mittlere Latenz/Aufgabe 19.5 ms vs. 20.8 ms (Faktor 1.07); Tokens und Erfolgsquote sind identisch, weil die Policy dieselbe ist.
- **Mehraufwand gegenüber Einzelagent:** `agentlab` nutzt im Mittel 2.10 Modellaufrufe und 2.60 Agenten pro Aufgabe.

## 5. Skalierbarkeit

Synthetische Multi-Part-Aufgaben mit `n` unabhängigen Rechen-Teilschritten (Offline-Backend, frische Datenbank pro Lauf, Seed wie Hauptlauf).

| Parallelität | Teile | Erfolgsquote | Mittlere Latenz (ms) | Tokens/Aufgabe |
|---:|---:|---:|---:|---:|
| 1 | 2 | 100.0% | 3.4 | 241.0 |
| 1 | 4 | 100.0% | 4.9 | 493.0 |
| 1 | 8 | 100.0% | 10.6 | 986.0 |
| 1 | 16 | 100.0% | 14.7 | 1979.0 |
| 1 | 32 | 100.0% | 29.2 | 3967.0 |
| 4 | 2 | 100.0% | 3.0 | 224.0 |
| 4 | 4 | 100.0% | 4.2 | 482.5 |
| 4 | 8 | 100.0% | 7.5 | 990.5 |
| 4 | 16 | 100.0% | 14.1 | 1979.0 |
| 4 | 32 | 100.0% | 22.4 | 3967.0 |
| 8 | 2 | 100.0% | 3.4 | 224.0 |
| 8 | 4 | 100.0% | 5.3 | 473.5 |
| 8 | 8 | 100.0% | 8.6 | 989.0 |
| 8 | 16 | 100.0% | 15.5 | 1958.0 |
| 8 | 32 | 100.0% | 23.6 | 3971.0 |

Beobachtung Tokens: Von n=2 auf n=32 steigen die Tokens/Aufgabe um Faktor 16.5, der Teilefaktor ist 16.0 (nahezu linear). Die Scope-Optimierung aus Iteration 2 begrenzt den Worker-Prompt auf die eigene Teilaufgabe; das Gesamtziel bleibt nur für Planung und Code-Spezifikation erhalten.
Beobachtung Latenz: Bei n=32 ist Breite 4 mit 22.4 ms gegenüber Breite 1 mit 29.2 ms um Faktor 1.31 schneller. Der Gewinn ist begrenzt, weil das Offline-Backend extrem schnell ist und SQLite-Schreibvorgänge sowie der Python-GIL die Parallelität einschränken.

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
