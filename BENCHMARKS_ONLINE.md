# BENCHMARKS_ONLINE

Dieser Bericht wird automatisch aus einem echten Lauf mit einem lokalen OpenAI-kompatiblen Modell erzeugt (`python3 -m agentlab benchmark-online`). Alle Zahlen stammen aus den Rohdaten; nichts ist manuell eingetragen.

## 1. Methodik

- **Modell:** `qwen2.5-1.5b-instruct` (Datei `qwen2.5-1.5b-instruct-q4_k_m.gguf`, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`).
- **Laufzeit:** llama.cpp 1.2.0-dev (build 13435, commit 0c93da0d7), CPU, 2 threads, context 2048, 1 slot.
- **Server:** Build `b13435-0c93da0d7`, 1 Inferenz-Slot(s), Kontext 2048 Tokens.
- **Endpunkt:** `http://127.0.0.1:11434/v1` (OpenAI-kompatibel, `/chat/completions`).
- **Datensatz:** 30 Aufgaben = 20 gehaltene Korpus-Testaufgaben + 10 neue Freitextaufgaben; 1 Wiederholung(en), Seed `20261218`, Temperatur `0.0` (greedy).
- **Bewertung:** unabhängige, deterministische Ground-Truth-Prüfung. Zahlen mit Toleranz `1e-6`, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks in isolierten Subprozessen; Freitext gegen vorab festgelegte Rubric-Checks (z. B. exakte Antwort, Wortgrenze, Schlüsselbegriffe). `success` verlangt volle Punktzahl; `Qualität` ist der Anteil bestandener Prüfungen.
- **Tokens:** echte `prompt_tokens` und `completion_tokens` aus dem `usage`-Feld der Modellantwort (keine Zeichenlängen-Schätzung).
- **Latenz:** Wanduhrzeit pro Aufgabe inklusive Planung, Verifikation, SQLite und Code-Sandbox; zusätzlich die Summe der Backend-Latenz aller Modellaufrufe.
- **Kosten:** aus echten Tokens und konfigurierten Preisen; lokales Modell standardmäßig 0 USD (keine API-Abrechnung, Strom/Hardware nicht gemessen).
- **Host:** 2 CPU-Kerne, `Linux-7.0.0-38-generic-x86_64-with-glibc2.39`, Python 3.12.3.
- **Systeme:**
  - `single` (single, parallel=1, planner=auto): Einzelagent-Baseline: ein echter Modellaufruf pro Aufgabe, kein Planer, keine Verifikation, keine Wiederholungen.
  - `agentlab` (agentlab, parallel=4, planner=auto, Policy `{'explore': {}, 'prompt_strategy': 'fixed_base'}`): AgentLab mit der stabilen offline-evolvierten Policy (feste Basis-Prompts, keine zusätzlichen Kandidaten), nur echtes Modell, strukturierter/LLM-Planer, Verifier und begrenzte Wiederholungen.

> **Gültigkeit der Aussage:** Gemessen wird ein kleines, quantisiertes lokales Modell auf CPU. Die Zahlen zeigen das Zusammenspiel von AgentLab mit einem echten LLM auf dieser festen Stichprobe. Sie sind kein Nachweis für Frontier-Modelle und keine statistisch signifikante Aussage.

## 2. Gesamtergebnisse

| System | Erfolgsquote | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Prompt-Tokens/Aufgabe | Completion-Tokens/Aufgabe | Fehlerquote | Latenz Mittel (ms) | Latenz Median (ms) | Backend-Latenz Mittel (ms) | Modellaufrufe/Aufgabe | Agenten/Aufgabe | Kosten (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `single` | 36.7% | 0.378 | 284.2 | 775.18 | 256.3 | 27.9 | 0.0% | 2569.2 | 1883.7 | 2569.1 | 1.00 | 1.00 | 0.000000 |
| `agentlab` | 43.3% | 0.517 | 1387.2 | 3201.31 | 1246.8 | 140.4 | 13.3% | 17216.5 | 11226.7 | 32489.8 | 5.20 | 2.73 | 0.000000 |

95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples): `single`: Erfolg 20.0%–53.3%, Qualität 0.200–0.544, Tokens/Aufgabe 260.8–307.6; `agentlab`: Erfolg 26.7%–63.3%, Qualität 0.355–0.683, Tokens/Aufgabe 1019.2–1741.4.

### Vergleich zum Einzelagenten

- `agentlab` gegenüber `single`: +6.7 Prozentpunkte Erfolgsquote, +0.139 Qualität, Faktor 4.88 Tokens/Aufgabe, Faktor 6.70 Wanduhrzeit/Aufgabe.

### Ergebnisse nach Aufgabenkategorie

| System | code | freetext | multi_part | single_part |
|---|---|---|---|---|
| `single` | 75.0% / 0.750 / 371.5 Tok./Aufgabe / 6049 ms | 80.0% / 0.800 / 223.0 Tok./Aufgabe / 760 ms | 0.0% / 0.033 / 340.8 Tok./Aufgabe / 3627 ms | 0.0% / 0.000 / 233.8 Tok./Aufgabe / 1503 ms |
| `agentlab` | 75.0% / 0.750 / 772.8 Tok./Aufgabe / 12989 ms | 70.0% / 0.700 / 728.9 Tok./Aufgabe / 8396 ms | 0.0% / 0.250 / 2700.7 Tok./Aufgabe / 33063 ms | 50.0% / 0.500 / 705.0 Tok./Aufgabe / 8325 ms |

Format: Erfolgsquote / Qualität / Tokens pro Aufgabe / mittlere Wanduhrzeit.

## 3. Korpus und Freitext getrennt

| System | Teil | Aufgaben | Erfolgsquote | Qualität | Tokens/Aufgabe | Latenz Mittel (ms) | Backend-Latenz Mittel (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| `single` | Korpus-Test | 20 | 15.0% | 0.167 | 314.9 | 3473.9 | 3473.9 |
| `single` | Freitext | 10 | 80.0% | 0.800 | 223.0 | 759.7 | 759.6 |
| `agentlab` | Korpus-Test | 20 | 30.0% | 0.425 | 1716.4 | 21626.6 | 44481.2 |
| `agentlab` | Freitext | 10 | 70.0% | 0.700 | 728.9 | 8396.3 | 8507.1 |

## 4. Plan-Reparaturen

| System | Aufgabe | Reparaturen | Strategien |
|---|---|---:|---|
| `agentlab` | `T-M1` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M2` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M3` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M4` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M5` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M6` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M7` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M8` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M9` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-M10` | 2 | escalate_general, escalate_general |
| `agentlab` | `T-S1` | 1 | escalate_general |
| `agentlab` | `T-S2` | 1 | escalate_general |
| `agentlab` | `T-S4` | 1 | escalate_general |
| `agentlab` | `T-S5` | 1 | escalate_general |
| `agentlab` | `T-C3` | 1 | escalate_general |
| `agentlab` | `FT-2` | 1 | escalate_general |
| `agentlab` | `FT-5` | 1 | escalate_general |
| `agentlab` | `FT-8` | 1 | escalate_general |

Summe der Reparaturstrategien: `escalate_general`: 28.

## 5. Fehleranalyse

36 von 60 Läufen haben nicht die volle Punktzahl erreicht.

| System | Aufgabe | Kategorie | Status | Qualität | Detail | Antwortvorschau |
|---|---|---|---|---:|---|---|
| `single` | `T-M1` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=28 part2="Verify first; then repeat. Errors teach better prompts!" part3=total=30; mean=7; median=8; range=6 |
| `single` | `T-M2` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=Multi-Agent Systems part2=18 part3=24 |
| `single` | `T-M3` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=11.0 \| part2="Small steps compound. Careful checks catch silent errors." \| part3=total=45; mean=7.0; median=7; min=4 |
| `single` | `T-M4` | multi_part | completed | 0.33 | parts 1/3; wrong: part1,part2 | part1=three two one part2=6.25; 4.5; 4.5; 3.5 part3=true |
| `single` | `T-M5` | multi_part | completed | 0.00 | parts 0/4; wrong: part1,part2,part3,part4 | part1=65 \| part2=20 \| part3=Parallel agents explore. One integrator selects. \| part4=learn_from_every_error_operation_lower_then_slug |
| `single` | `T-M6` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=20+15+5+10 part2=(3+5)*(12-4)/16 part3=True and (False or not True) |
| `single` | `T-M7` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=True \| part2=20 \| part3="total=40; mean=7.0; median=8; range=4" |
| `single` | `T-M8` | multi_part | completed | 0.00 | parts 0/4; wrong: part1,part2,part3,part4 | part1=fail-fast,learn,retry part2=4 part3=28 part4=5;2;7 |
| `single` | `T-M9` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=65 \| part2=true \| part3="Plan. Delegate. Verify. Integrate." |
| `single` | `T-M10` | multi_part | completed | 0.00 | parts 0/3; wrong: part1,part2,part3 | part1=total=45; mean=12.6; median=14; range=7 part2="agentlab2026" part3=8 * (4 + 3) - (20 / 5) ** 2 = 44 |
| `single` | `T-S1` | single_part | completed | 0.00 | scalar mismatch | 17 * 6 + 45 / 9 = 108 |
| `single` | `T-S2` | single_part | completed | 0.00 | scalar mismatch | The text "Fast, simple, and correct." contains 4 words. |
| `single` | `T-S3` | single_part | completed | 0.00 | scalar mismatch | "Gamma Beta Alpha" |
| `single` | `T-S4` | single_part | completed | 0.00 | scalar mismatch | ```python import numpy as np  data = np.array([5, 10, 15, 20]) mean = np.mean(data) median = np.median(data) range_ = np.max(data) - np.min(data)  mean, median, range_ ``` |
| `single` | `T-S5` | single_part | completed | 0.00 | scalar mismatch | The next number in the sequence is 160. |
| `single` | `T-S6` | single_part | completed | 0.00 | scalar mismatch | true |
| `single` | `T-C3` | code | completed | 0.00 | name not allowed: print | ```python def slugify(text):     import re     text = text.lower()     text = re.sub(r'\W', '-', text)     text = text.strip('-')     return text  # Check function print(slugify("A |
| `single` | `FT-5` | freetext | completed | 0.00 | rubric 0/1; failed: exact_answer | 1 |
| `single` | `FT-7` | freetext | completed | 0.00 | rubric 0/1; failed: exact_answer | Yes. |
| `agentlab` | `T-M1` | multi_part | failed | 0.00 | s3: metric mean: expected '6.6666666667', got '7' |  |
| `agentlab` | `T-M2` | multi_part | completed | 0.67 | parts 2/3; wrong: part1 | part1=Multi-Agent Systems! \| part2=162 \| part3=20 |
| `agentlab` | `T-M3` | multi_part | failed | 0.00 | s3: metric total: expected '55', got '40' |  |
| `agentlab` | `T-M4` | multi_part | completed | 0.33 | parts 1/3; wrong: part2,part3 | part1=FOUR THREE TWO ONE \| part2=To compute the total, mean, median, and range of the given data set: 2.5, 4.0, 7.5, 5.0, follow these steps:  1. **Total**: Sum all the numbers.    |
| `agentlab` | `T-M5` | multi_part | completed | 0.50 | parts 2/4; wrong: part2,part3 | part1=75 \| part2=100 \| part3=Parallel agents explore. \| part4=learn-from-every-error |
| `agentlab` | `T-M6` | multi_part | completed | 0.33 | parts 1/3; wrong: part1,part2 | part1=total: 50, mean: 12.5, max: 20, min: 5, count: 4 \| part2=2 \| part3=false |
| `agentlab` | `T-M7` | multi_part | completed | 0.33 | parts 1/3; wrong: part1,part2 | part1=The text "It works. Does it scale? Test it repeatedly." suggests that the subject has been successful in a particular task or project, and it is asking if the results can be  |
| `agentlab` | `T-M8` | multi_part | failed | 0.00 | s4: metric range: expected '8', got '4' |  |
| `agentlab` | `T-M9` | multi_part | completed | 0.33 | parts 1/3; wrong: part1,part3 | part1=11 \| part2=false \| part3=Plan, Delegate, Verify, Integrate. |
| `agentlab` | `T-M10` | multi_part | failed | 0.00 | s3: expected 40, got 120 |  |
| `agentlab` | `T-S1` | single_part | completed | 0.00 | scalar mismatch | 17 * 6 + 45 / 9 = 102 + 5 = 107 |
| `agentlab` | `T-S2` | single_part | completed | 0.00 | scalar mismatch | The text "Fast, simple, and correct" is a set of three adjectives describing qualities or characteristics. |
| `agentlab` | `T-S4` | single_part | completed | 0.00 | scalar mismatch | mean: 12.5, median: 15, range: 15 |
| `agentlab` | `T-C3` | code | completed | 0.00 | name not allowed: print | ```python def slugify(text):     return '-'.join([c for c in text.lower() if c.isalnum()]).strip('-')  # Check function print(slugify("Agent Lab"))  # Output: "agent-lab" print(slu |
| `agentlab` | `FT-5` | freetext | completed | 0.00 | rubric 0/1; failed: exact_answer | 4 |
| `agentlab` | `FT-7` | freetext | completed | 0.00 | rubric 0/1; failed: exact_answer | part4=Yes |
| `agentlab` | `FT-8` | freetext | completed | 0.00 | rubric 0/1; failed: exact_answer | 240 kilometers |

## 6. Kosten

- `single`: Gesamtkosten 0.000000 USD, Kosten pro Erfolg 0.00 USD, 8527 echte Tokens.
- `agentlab`: Gesamtkosten 0.000000 USD, Kosten pro Erfolg 0.00 USD, 41617 echte Tokens.

Konfigurierte Preise: `0.0` USD pro 1k Prompt-Tokens und `0.0` USD pro 1k Completion-Tokens. Bei einem lokalen Modell entstehen keine API-Gebühren; Strom- und Hardwarekosten sind nicht enthalten und wurden nicht gemessen.

## 7. Rohdaten und Reproduktion

- Vollständige Einzelaufzeichnungen: `benchmarks/results/benchmark_online.json`.
- Modelldatei: `qwen2.5-1.5b-instruct-q4_k_m.gguf`, SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`.
- Reproduktion (Server muss laufen, z. B. `llama-server -m <model.gguf> --host 127.0.0.1 --port 11434 -c 2048 -t 2 -np 1 --no-webui`):

```bash
export AGENTLAB_BASE_URL="http://127.0.0.1:11434/v1"
export AGENTLAB_MODEL="qwen2.5-1.5b-instruct"
python3 -m agentlab benchmark-online --repeats 1 --seed 20261218 --out benchmarks/results/benchmark_online.json --md BENCHMARKS_ONLINE.md
```

- Jeder Lauf nutzt frische temporäre Home-Verzeichnisse; Gesprächsspuren und Speicherinhalte der Benchmark-Läufe werden nicht dauerhaft abgelegt.
- Der Offline-Referenzbenchmark bleibt getrennt in `BENCHMARKS.md` dokumentiert; Offline-Zahlen werden nicht als Online-Ergebnisse verwendet.

## 8. Grenzen der Aussage

- Kleine Stichprobe: 30 Aufgaben (20 Korpus + 10 Freitext) und standardmäßig eine greedy Wiederholung.
- Die Ergebnisse gelten für dieses kompakte quantisierte lokale Modell und den CPU-Host, nicht für Frontier-LLMs.
- Die Freitextbewertung nutzt feste deterministische Rubrics; andere gültige Formulierungen können an strengen Prüfungen scheitern.
- Der lokale Modellserver hat einen Inferenz-Slot; clientseitige Parallelität beschleunigt die Generierung nicht.
- Es wurde kein gehostetes oder kostenpflichtiges LLM evaluiert; die Kosten enthalten weder Hardware noch Strom.
- Es wird keine statistische Signifikanz behauptet; die Konfidenzintervalle beschreiben nur die Streuung über Aufgaben.
- Freitextaufgaben sind neu und nicht Teil des Offline-Korpus; die Ground Truth ist handgeschrieben und die Rubrics sind vor der Messung festgelegt.
- Der Bericht ersetzt keine statistische Signifikanzprüfung; die Konfidenzintervalle sind Bootstrap-Intervalle über Aufgaben.
