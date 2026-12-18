# EXPERIMENTS

Alle hier genannten eigenen Zahlen stammen aus den Rohdaten `benchmarks/results/benchmark.json` (finaler Lauf) bzw. `benchmarks/results/benchmark_iteration1.json` (vor der Scope-Optimierung). Reproduktion:

```bash
python3 -m agentlab benchmark --repeats 3 --seed 20261218 \
  --out benchmarks/results/benchmark.json --md BENCHMARKS.md
```

## 1. Hypothesen

| ID | Hypothese | Status nach Messung |
|---|---|---|
| H1 | Zerlegung + unabhängige Verifikation verbessern die Erfolgsquote bei mehrteiligen Aufgaben unter einem begrenzten Modell | **bestätigt** für das Offline-Backend: 50 % → 100 % |
| H2 | Der Mehraufwand an Tokens pro Aufgabe ist höher als pro erfolgreicher Lösung | **bestätigt**: Faktor 3,42 pro Aufgabe, Faktor 1,71 pro Erfolg |
| H3 | Zusätzliche Code-Kandidaten (`k=2`) bringen bei deterministischem Backend keinen Qualitätsgewinn, kosten aber Tokens | **bestätigt**: gleiche Qualität, 16,9 % mehr Tokens im Vorher/Nachher-Vergleich |
| H4 | Das vollständige Gesamtziel in jedem Worker-Prompt skaliert quadratisch und verschwendet Tokens | **bestätigt**: bei 32 Teilen 14.787,5 Tokens; Scope-Optimierung senkt auf 3.967,0 (−73,2 %) |
| H5 | Mehr Parallelität senkt die Wanduhrzeit bei unabhängigen Teilen | **teilweise bestätigt**: bei 32 Teilen Faktor 1,31 (Breite 4 vs. 1); Breite 8 bringt keinen Zusatznutzen |
| H6 | Isolierte Policy-Evolution findet eine ressourceneffizientere Policy ohne Qualitätsverlust | **bestätigt**: Dev-Tokens 373,4 → 301,3 (−19,3 %), Qualität unverändert 1,0 |
| H7 | Der UCB-Prompt-Optimierer verbessert die Qualität auf dem Offline-Backend | **nicht bestätigt / nicht testbar**: Prompttext ändert die deterministische Rechenlogik nicht; nur Promptlänge beeinflusst Tokens. Mechanismus separat mit skriptgesteuertem Backend getestet |
| H8 | Der Annahme-Gate ist robust gegenüber Latenzrauschen | **widerlegt für Einzelmessungen**: `lean-fixed-base` wurde wegen +11,7 % Latenz abgelehnt, obwohl es 7 % weniger Tokens als die aktive Policy hatte |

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

## 3. Experiment A: Hauptbenchmark (finaler Stand)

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

## 4. Experiment B: Isolierte Policy-Evolution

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

## 5. Experiment C: Ablationen

- **Initial-Policy vs. evolvierte Policy (Test-Split):** 391,95 → 325,48 Tokens/Aufgabe (−16,9 %); Kategorie Code 668,8 → 334,2 (−50,0 %); `multi_part` 446,2 → 448,2 (+0,4 %, UCB-Promptvariation); `single_part` 116,9 → 115,2 (−1,5 %). Modellaufrufe 2,30 → 2,10. Erfolgsquote 100 % in beiden.
- **Parallelität (Breite 4 vs. 1):** 19,53 vs. 20,84 ms Mittel (−6,3 %), Median 4,07 vs. 4,55 ms. Bei den kurzen Testaufgaben gibt es wenig Parallelisierungspotenzial; der Effekt wird im Skalierbarkeitstest deutlicher.
- **Deterministischer Integrator:** kein LLM-Aufruf für die Endintegration; 4 Agenten bei einer 3-teiligen Aufgabe bedeuten 3 Worker + 1 Integrator, aber nur 3 Modellaufrufe.

## 6. Experiment D: Iteration 1 vs. Iteration 2 (Prompt-Scoping)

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

## 7. Experiment E: Skalierbarkeit und Parallelität (final)

| Teile | Breite 1: Latenz (ms) / Tokens | Breite 4: Latenz (ms) / Tokens | Breite 8: Latenz (ms) / Tokens |
|---:|---:|---:|---:|
| 2 | 3,39 / 241 | 3,03 / 224 | 3,42 / 224 |
| 4 | 4,94 / 493 | 4,19 / 482,5 | 5,34 / 473,5 |
| 8 | 10,56 / 986 | 7,47 / 990,5 | 8,58 / 989,0 |
| 16 | 14,70 / 1.979 | 14,12 / 1.979 | 15,49 / 1.958 |
| 32 | 29,25 / 3.967 | 22,40 / 3.967 | 23,59 / 3.971 |

Alle 30 Läufe waren erfolgreich. Breite 4 ist bei 32 Teilen Faktor 1,31 schneller als Breite 1; Breite 8 ist wegen höheren Thread-Overheads nicht besser als Breite 4. Tokens sind über Breiten nahezu identisch (kleine Unterschiede durch UCB-Promptvarianten). Schlussfolgerung: Standardbreite 4 ist für diese Umgebung ein guter Kompromiss; bei echten Netzwerk-LLMs mit hoher Latenz ist der Parallelitätsgewinn deutlich größer zu erwarten (zu testen).

## 8. Experiment F: Tests, Sicherheit, Last

- **Automatisierte Tests:** 100 Tests, alle bestanden; Laufzeit ca. 5,4–5,6 s. Abdeckung: Tools/Rechner/Sandbox, Planung inkl. LLM-Planvalidierung, Store/Gedächtnis, Engine inkl. Retry/Reflexion/Exploration, Pause/Resume/Crash-Recovery, Router/Prompts/HTTP-Adapter, Evolution/Isolation, CLI, Sicherheit, Last.
- **Sicherheitstests:** u. a. 11 statisch blockierte Code-Muster, injizierte Checks, Endlosschleife (Timeout < 5 s), Speicherbombe (1 GB String), SQL-Injection in Werten, ungültige LLM-Pläne, Policy-Injection. Alle bestanden.
- **Lasttests:** 12 Aufgaben parallel über 4 Threads auf einer geteilten App/Datenbank; 24-Teile-DAG mit Breite 8 (Tokengrenze im Test < 4.500, Laufzeit < 20 s); Queue mit automatischer Wieder-Einreihung über 4 Jobs bis zum Abschluss. Alle bestanden.
- **Paketierung:** `python3 -m pip wheel . --no-build-isolation --no-deps` erzeugte erfolgreich `agentlab-0.1.0-py3-none-any.whl` (65.286 Bytes). Ein `pip install -e .` in der Systemumgebung wurde durch PEP 668 (externally managed) blockiert; eine frische venv in dieser VM enthielt kein `setuptools`. Deshalb ist der Editable-Install hier nicht end-to-end verifiziert; `python3 -m agentlab` ist der getestete Standardweg.

## 9. Fehlgeschlagene oder verworfene Ansätze

| Ansatz | Ergebnis | Konsequenz |
|---|---|---|
| Best-of-k für alle Arten im Offline-Regime | mehr Tokens, keine Genauigkeitsgewinne | nur per Policy, Startwert nur Code; Evolution reduziert auf 1 |
| LLM für Endintegration | nicht implementiert | deterministischer Integrator, keine Formatdrift, keine Zusatzkosten |
| `lean-fixed-base` sofort übernehmen | Latenzrauschen verhindert reproduzierbare Entscheidung | Gate überarbeiten (Roadmap R-03) |
| Vollständige statische `__`-Sperre in Code-Checks | blockierte legitime Eingabe `"AgentLab__2026"` | auf Attribut-/Format-Verbot umgestellt, Exploit-Tests ergänzt |
| Unicode-Transliteration im `slug`-Tool | inkonsistent zum Code-Rezept (`aou-test` vs. `test`) | ASCII-strikte Semantik vereinheitlicht |
| Größere Offline-Sprachabdeckung (Freitext-Wortprobleme) | nicht umgesetzt | bewusst zugunsten eines ehrlichen, klar begrenzten Referenzmodells und Online-Adapters |

## 10. Reproduktionshinweise und Streuung

- Die Token- und Aufrufzahlen sind deterministisch bis auf die UCB-Promptvariantenwahl bei Einzelaufgaben (leicht unterschiedliche Promptlängen). Die Erfolgsquote ist über alle 3 Wiederholungen identisch.
- Latenzen streuen maschinen- und lastabhängig; Vergleiche unter 10 % gelten als rauschanfällig.
- `benchmark_iteration1.json` dokumentiert den Stand vor der Scope-Optimierung; `benchmark.json` den finalen Stand. Beide gehören zum Projektgedächtnis.
