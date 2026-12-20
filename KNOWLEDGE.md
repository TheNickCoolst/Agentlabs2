# KNOWLEDGE

Dieses Dokument trennt **Literaturwissen** (mit Quellen), **eigene gemessene Erkenntnisse** und **offene Fragen**. Zahlen aus fremden Arbeiten sind Literaturangaben und wurden nicht im Rahmen dieses Projekts nachgerechnet.

## 1. Recherchemethodik

Die Recherche wurde mit Websuche und einem spezialisierten Recherche-Agenten durchgeführt. Bevorzugt wurden Primärquellen: arXiv, ACL Anthology, NeurIPS-/ICLR-/PMLR-Proceedings und offizielle Repositories. Der Recherchestand umfasst Veröffentlichungen bis 2026. Kennzeichnung:

- **[F]** von der jeweiligen Quelle berichtet oder im Recherchebericht belegt;
- **[E]** Einschätzung des Rechercheberichts bzw. Übertragung auf AgentLab, keine Tatsachenbehauptung.

## 2. Landschaft existierender Multi-Agenten-Systeme

| Arbeit | Kernidee | Berichtete Stärke | Schwächen / Risiken | Quelle |
|---|---|---|---|---|
| **AutoGen** | Konversationsprogrammierung mit LLM-, Tool- und Human-Agenten | flexible Gruppenchats, schnelle Prototypen | **[F]** v0.4 wegen API-/Robustheits-/Debugging-Grenzen neu entworfen; 2025 Ankündigung des Microsoft Agent Framework; Repository 2026 archiviert. **[E]** teure Mehrparteienchats, Fehler- und Kontextpropagation | [1], [2], [3], [4] |
| **CrewAI** | rollenbasierte Crews plus eventgetriebene Flows | niedrige Einstiegshürde; Flows bringen deterministische Kontrolle zurück | **[F]** kein begutachtetes Originalpaper gefunden; Evidenz überwiegend vom Projekt. **[E]** Delegation erzeugt Kontext-/Tokenwachstum; Ablauf deterministisch, Inhalt nicht | [5], [6] |
| **LangGraph** | Graph aus State, Nodes, Edges mit Checkpointer | unterbrechbare, fortsetzbare, auditierbare Langläufer | **[F]** Checkpoints an Super-Step-Grenzen; nach Interrupt/Retry startet der Node neu, Seiteneffekte können doppelt laufen. **[E]** Graphdeterminismus ≠ Modellreproduzierbarkeit | [7], [8] |
| **MetaGPT** | SOP als Rollenprompts und strukturierte Artefakte | **[F]** SoftwareDev-Executability 3,75 vs. 2,25 bei ChatDev, aber 31.255 vs. 19.292 Tokens; geringerer menschlicher Revisionsaufwand (0,83 vs. 2,5) | **[F]** höherer Tokenaufwand; SOP handgebaut. **[E]** Rollenprompts statt Kommunikationsprotokoll-Optimierung, wachsende Kontexte | [9] |
| **ChatDev** | Chat-Chain mit Rollendialogen und „communicative dehallucination“ | **[F]** 148,2 s und 22.949 Tokens pro Software (Paperangabe) | **[F]** Qualitätsmessung überwiegend Proxy/Modellbewertung; Autoren nennen Überschätzung der Agentenfähigkeiten und Output-Randomität. **[E]** Fehlerfortpflanzung über Dialoge | [10], [11] |
| **OpenHands** | Event-Stream-Plattform mit Docker-Sandbox, Shell, Browser, IPython; CodeAct | **[F]** vollständige Infrastruktur mit Benchmarks; ICLR 2025 | **[F]** kompletter SWE-bench-Lauf ca. 6.900 USD (Annahme 3 USD/Instanz); stark modellabhängig. **[E]** Sandbox verhindert keine Prompt-Injection oder Datenabfluss | [12], [13] |
| **SWE-agent** | Agent-Computer Interface mit spezialisierten Lese-/Editier-/Suchbefehlen | **[F]** 12,47 % SWE-bench full, 18,0 % Lite mit GPT-4 Turbo; Ø 1,59/1,67 USD pro Instanz | **[F]** sehr sensibel für Fenstergröße, Suchmodus und Editierbefehle; erfolglose Läufe kosten mehr; Projekt empfiehlt inzwischen das einfachere mini-SWE-agent | [14], [15] |
| **AFlow** | MCTS-Suche über codebasierte Agenten-Workflows | **[F]** ICLR 2025 Oral; auf sechs Datasets durchschnittlich 5,7 % besser als SOTA; kleinere Modelle erreichten HumanEval zu 4,55 % der GPT-4o-Inferenzkosten | **[F]** Workflow-Erzeugung nutzt LLM-Optimierung und wiederholte Evaluierung. **[E]** Suchkosten zusätzlich, Overfitting auf Benchmark-Verteilung, überwiegend Offline-Reasoning | [16], [17] |
| **DSPy** | deklarative Module/Signatures; Compiler optimiert Prompts/Gewichte anhand einer Metrik | **[F]** systematisch statt Prompt-Bastelei, modular, dateneffizient; ICLR 2024 | **[F]** Qualität hängt von Metrik und Daten ab; Optimierung kostet viele Modellaufrufe; Demo-Tuning neigt zu Overfitting | [18], [19] |
| **Reflexion** | Actor, Evaluator, Selbstreflexion; verbale Lehren ohne Gewichtsänderung | **[F]** wiederholte Versuche ohne Fine-Tuning, gut bei klaren Signalen | **[F]** Abhängigkeit von Selbstbewertung/Heuristiken, keine Erfolgsgarantie, zusätzliche Inferenzkosten. **[E]** falsche Reflexionen können Folgeversuche kontaminieren | [20] |
| **Voyager** | Curriculum, wachsende ausführbare Skill-Bibliothek, Selbstverifikation in Minecraft | **[F]** 63 Items, 3,3× mehr als Baselines, Transfer in neue Welt | **[F]** nur Minecraft/GPT-4, wenige Trials, Codehalluzinationen und Kosten dokumentiert. **[E]** keine Breitentransfer-Evidenz | [21] |
| **Agentless** | feste Pipeline: Lokalisierung → Reparatur → Patchvalidierung | **[F]** SWE-bench Lite 32,00 % (96/300) für Ø 0,70 USD; FSE-Fassung 32,67 % für 0,68 USD | **[F]** nur 94/300 generierte Reproduktionstests erkannten den Ground-Truth-Patch; Lite enthält fehlerhafte/leckende Aufgaben. **[E]** starke einfache Baseline, kein allgemeiner Tool-Agent | [22], [23] |
| **Mixture-of-Agents** | geschichtete Proposer- und Aggregator-Modelle | **[F]** 65,1 % AlpacaEval 2.0 (Open Source) vs. 57,5 % GPT-4o (Paperangabe) | **[F]** hohe Time-to-first-Token, viele Aufrufe, Aggregator als Engpass; Evaluation präferenzbasiert. **[E]** Präferenzurteil belegt keine Fakten- oder Agentenleistung | [24], [25] |
| **ReAct** | Wechsel aus Thought, Action, Observation | **[F]** interpretierbar, externes Wissen, Erfolge in ALFWorld/WebShop | **[F]** prompt-sensitiv, Schleifen und Kontextwachstum; unabhängige Studie fand nur geringen Beitrag der Reasoning-Traces und starke Abhängigkeit von Beispielähnlichkeit | [26], [27] |
| **AgentBench** | acht interaktive Umgebungen (OS, DB, KG, Spiele, Web …) | **[F]** breite Multi-Turn-Diagnostik; belegt Defizite bei Planung und Instruction Following | **[F]** feste, teils künstliche Umgebungen; überwiegend Einzel-LLMs; keine systematischen Kosten-/Sicherheitsmetriken | [28], [29] |
| **SWE-bench** | 2.294 echte GitHub-Issues, Bewertung über Fail-to-Pass-Tests | **[F]** realistische Repository-Änderungen in reproduzierbaren Containern | **[F]** Python-only; Tests messen weder Lesbarkeit noch Wartbarkeit; Folgearbeiten finden Solution Leakage/weak tests sowie 7,8 % fälschlich „korrekte“ Patches bei vollständigen Entwicklertests | [30], [31], [32] |
| **GAIA** | 466 reale Assistenzfragen mit Web, Dateien, Multimodalität, Tools | **[F]** realitätsnah, automatisiert, schwere Aufgaben | **[F]** nur finale Antworten geprüft; dynamisches Web, Kontamination, verdeckte Antworten. **[E]** Exact Match bestraft Formatabweichungen, Lösungsweg ungeprüft | [33], [34] |
| **Why Do Multi-Agent LLM Systems Fail?** | MAST-Fehlertaxonomie aus 150 Traces, 14 Fehlermodi in 3 Kategorien | **[F]** Inter-Annotator-κ = 0,88; Kategorien Systemdesign, Inter-Agenten-Misalignment, Task-Verifikation; u. a. Step Repetition 15,7 %, Task Derailment 7,4 %, Reasoning-Action-Mismatch 13,2 % | **[F]** kein universell überlegener Architekturtyp; MetaGPT hatte gegenüber ChatDev 60–68 % weniger FC1/FC2-Fehler, dafür 1,56× mehr FC3. **[E]** Fehlerpropagation und Architekturabhängigkeit sind zentrale Probleme | [35] |

## 3. Querschnittsbefunde

1. **Keine universell überlegene Architektur.** Die MAST-Analyse findet kein pauschal besseres Multi-Agenten-Design; Fehlerklassen verschieben sich mit der Architektur. Mehr Agenten bedeuten mehr Fehlerstellen, mehr Kontext und mehr Aufrufe. [35]
2. **Kosten entstehen durch Retries, Evaluatoren und erfolglose Trajektorien**, nicht nur durch Tokenpreise. OpenHands nennt ca. 6.900 USD für einen SWE-bench-Lauf; SWE-agent berichtet teurere erfolglose Läufe; AFlow bezahlt die Workflow-Suche zusätzlich. [12], [14], [16]
3. **Einfache, feste Pipelines sind starke Baselines.** Agentless erreicht 32 % auf SWE-bench Lite für unter 1 USD pro Aufgabe und schlägt damit viele komplexere Agenten. Jede Multi-Agenten-Architektur muss sich an solchen Baselines messen lassen. [22], [23]
4. **Deterministische Kontrolle ist nicht deterministische Modellausgabe.** Checkpointer und Graphen sichern Ablauf und Zustand, nicht die Antwort. Reproduzierbarkeit braucht feste Seeds, versionsgebundene Prompts/Modelle und getestete Wiederanläufe. [7], [8]
5. **Unabhängige Verifikation ist wertvoller als Selbstbewertung.** Reflexion und Selbstkorrektur hängen an der Qualität des Evaluators; LLM-as-Judge kann korrelierte Fehler nicht zuverlässig erkennen. Deterministische Orakel (Tests, Neuberechnung) sind zu bevorzugen, wo sie existieren. [20], [35]
6. **Rollen und SOPs allein lösen keine Koordination.** MetaGPT verbessert Executability gegenüber ChatDev, zahlt aber mit mehr Tokens; CrewAI-Flows zeigen den Bedarf an expliziter Ablaufsteuerung. [5], [6], [9]
7. **Evaluation ist selbst fehleranfällig.** SWE-bench Lite enthält leckende/fehlerhafte Aufgaben; präferenzbasierte Benchmarks wie AlpacaEval messen Präferenz, nicht Faktenrichtigkeit; GAIA prüft nur Endantworten. [24], [31], [32], [33]
8. **Sicherheit ist mehrschichtig.** Docker/Subprozesse begrenzen Ausführungsschäden, verhindern aber keine Prompt-Injection, Datenabflüsse oder manipulierten Tools. Kritische Seiteneffekte brauchen echte Freigaben und Tool-Allowlists. [12]
9. **Werkzeug- und Schnittstellendesign verändert Leistung messbar.** SWE-agents spezialisiertes ACI verändert Ergebnisse stärker als reine Modellwahl; das spricht für kleine, klar definierte Tools und Formate. [14]

## 4. Übertragung auf AgentLab

| Befund | Architekturentscheidung |
|---|---|
| Fehlerpropagation, Kontextverlust | expliziter DAG, jeder Teilschritt mit eigenem Prompt-Scope, deterministischer Integrator |
| teure Retries/Evaluatoren | Verifier ohne Modellkosten, nicht-wiederholbare Fehler stoppen sofort, Kandidatenzahl per Policy steuerbar |
| starke einfache Baseline | Einzelagent mit demselben Backend als Benchmark-Baseline; keine Behauptung ohne Vergleich |
| Selbstbewertung unzuverlässig | keine Selbstbewertung als Verifikation für strukturierte Aufgaben; deterministische Neuberechnung/Sandbox |
| Persistenz nur auf Super-Step-Ebene | Speicherung nach jedem Teilschritt/Attempt; Resume setzt `running`/`failed` zurück, `done` bleibt |
| Werkzeuggestaltung | kleine, begrenzte Tools mit klaren Eingaben und Fehlermeldungen; AST-Allowlist statt `eval` |
| Kostenexplosion durch Mehrparteienchats | sequenzielle/parallele Worker mit strukturierten Ergebnissen statt freiem Chat |
| Optimierung braucht Metrik | UCB-Prompt-Statistiken, Modell-Statistiken, isolierte Policy-Evolution mit Annahme-Gate |

## 5. Eigene gemessene Erkenntnisse (AgentLab)

Die Zahlen E-1 bis E-10 stammen aus `benchmarks/results/benchmark.json` (Seed `20261218`, Test-Split, 3 Wiederholungen, Offline-Backend). E-11 bis E-13 stammen aus `benchmarks/results/benchmark_online.json` (30 Aufgaben, echte lokale LLM-Aufrufe, 1 Wiederholung). E-14 stammt aus `benchmarks/results/sandbox_overhead_iteration7.json` (Iteration 7, Namespace-Sandbox). E-15 stammt aus `benchmarks/results/t_c3_recheck.json` (Iteration 8, T-C3-Recheck nach der `print`-Freigabe). E-16 stammt aus `benchmarks/results/sandbox_overhead.json` (Iteration 10, Seccomp-BPF). Details in `BENCHMARKS.md`, `BENCHMARKS_ONLINE.md` und `EXPERIMENTS.md`.

- **E-1:** AgentLab (evolvierte Policy) erreicht 100 % Erfolgsquote auf 20 Testaufgaben (60 Läufe) gegenüber 50 % des Einzelagenten-Baselines (erfolgreich bei Einzel- und Code-Aufgaben, 0 % bei Multi-Part). Das ist ein Architekturvergleich unter einem begrenzten Offline-Modell, kein LLM-Vergleich.
- **E-2:** Der Preis dafür sind im finalen Lauf 301,9 vs. 95,2 Tokens pro Aufgabe (Faktor 3,17); pro erfolgreicher Lösung 301,9 vs. 190,5 Tokens (Faktor 1,58), weil der Einzelagent die Hälfte der Aufgaben nicht löst. In Iteration 2 lagen die Werte bei 325,5 Tokens (Faktor 3,42 / 1,71).
- **E-3:** Kandidatenexploration für Code (`k=2`) brachte im deterministischen Offline-Regime keinen Qualitätsgewinn, kostete aber Tokens. Die Evolution führte über `explore={}`, UCB (325,5 Tokens) zu `explore={}`, `fixed_base` (301,9 Tokens; initial 391,9) auf dem Test-Split. Exploration ist für stochastische Modelle vorgesehen und muss dort neu gemessen werden.
- **E-4:** Die Scope-Optimierung (Iteration 2) senkte die Tokens bei Multi-Part-Aufgaben um 23 % (581,8 → 448,2) und bei 32 Teilen um 73 % (14.787,5 → 3.967,0) bei gleicher Erfolgsquote. Ursache: Worker-Prompts enthielten zuvor das vollständige Gesamtziel (O(n²)).
- **E-5:** Parallelität bringt im Offline-Regime nur begrenzte Latenzgewinne: Bei 32 Teilen 22,4 ms (Breite 4) vs. 29,2 ms (Breite 1), Faktor 1,31. Der Engpass ist nicht das Offline-Backend, sondern Thread-Pool-, SQLite- und GIL-Overhead.
- **E-6:** Die mittlere Latenz wird von Code-Aufgaben dominiert (Sandbox-Subprozess je Kandidat, ca. 75–100 ms). Median-Latenz über alle Aufgaben: 4,1 ms vs. 0,2 ms Einzelagent.
- **E-7:** Der Evolutions-Gate ist latenzrauschempfindlich: `lean-fixed-base` hatte 280,1 statt 301,3 Tokens/Aufgabe, wurde aber wegen 25,9 ms statt 23,2 ms (+11,7 %) abgelehnt. In Iteration 3 gelöst: gepaarte Baseline/Kandidat-Blöcke im selben Prozess, 3 Wiederholungen, Gate auf mittlerer Latenz; Endpolicy in 5/5 Läufen stabil. Der Median bleibt als Gate-Metrik ungeeignet.
- **E-8:** Eine deterministische Plan-Reparatur (Neu-Etikettieren, Aufteilen nummerierter Teile, Eskalation an ein allgemeines Modell) rettete in einem simulierten Planerversagen 16 von 16 Testaufgaben (0 % → 100 % Erfolg). Der Preis war ein zusätzlicher fehlgeschlagener General-Aufruf pro Aufgabe (70,0 → 449,7 Tokens im Mittel). Die Reparatur selbst kostet keine Modellaufrufe.
- **E-9:** Lehren-Nützlichkeit lässt sich ohne Modelltraining messen: Verbucht man je injizierter Lehre, ob die Runde verifiziert wurde, trennen sich hilfreiche (3/3) und schädliche (0/4) Lehren. Eine schädliche Lehre wurde pensioniert und aus dem Prompt entfernt (Lehren-Tokens 68 → 35). Die Übertragung auf echte Modellqualität ist offen.
- **E-10:** Bei 20 Testaufgaben sind Token-Mittelwerte nur grob bestimmt: Das 95-%-Bootstrap-Intervall für `agentlab` reicht von 239,8 bis 361,6 Tokens/Aufgabe (±20 %), die Erfolgsquote ist bei 100 % gesättigt. Kleine Unterschiede zwischen Systemen oder Iterationen sind daher nicht als signifikant zu werten.
- **E-11:** Mit einem echten lokalen `Qwen2.5-1.5B-Instruct` (Q4_K_M, CPU) verbesserte AgentLab auf 30 Aufgaben Erfolg (36,7 % → 43,3 %) und Qualität (0,378 → 0,517) gegenüber dem Einzelagenten, kostete aber 4,88× Tokens pro Aufgabe (284,2 → 1.387,2) und 6,70× Wanduhrzeit (2,57 s → 17,22 s). Die 95-%-Konfidenzintervalle überlappen (Erfolg 20,0–53,3 % vs. 26,7–63,3 %); mit einer Wiederholung ist das kein signifikanter Nachweis.
- **E-12:** Auf neuen Freitextaufgaben war AgentLab mit echtem LLM schlechter (70 % vs. 80 %) und teurer (728,9 vs. 223,0 Tokens pro Aufgabe). Der LLM-Planer zerlegte einfache Fragen teils falsch oder zu fein (`part4=Yes`), und `escalate_general` lieferte bei FT-8 eine falsche Antwort. Mehr Agenten und Verifier sind kein kostenloser Gewinn.
- **E-13:** Der Nicht-Leer-Verifier für `general` ist mit echten LLMs zu schwach: 28-mal `escalate_general` markierte teils falsche/falsch formatierte Antworten intern als verifiziert (z. B. T-S1 und T-S4), die externe Bewertung deckte es auf. Code-Fences mussten extrahiert werden; `print`-Demoaufrufe scheiterten an der Sandbox (T-C3). In Iteration 8 wurde `print` abgefangen erlaubt; der T-C3-Recheck zeigt, dass die Sandbox danach nicht mehr blockiert.
- **E-14:** Unprivilegierte Linux-Namespaces härten die Code-Sandbox ohne Container: Root read-only (`EROFS`), kein Netz (`ENETUNREACH`), eigener PID-Namespace und 8-MiB-tmpfs für `/tmp` sind in der VM nachweisbar. Der Preis ist ein Median-Overhead von 20,0 ms je Code-Prüfung (75,4 → 95,4 ms, Faktor 1,265); Erfolg, Qualität und Tokens des Offline-Benchmarks blieben für die feste Policy unverändert. Ohne User-Namespaces bleibt nur die Prozess-Sandbox; in Iteration 9 kam Seccomp-BPF hinzu (E-16; Iteration 10 schloss Metadaten-Lücken und maß den Offline-Benchmark neu), AppArmor/cgroups/Container bleiben offen.
- **E-15:** Harmloses `print` lässt sich ohne Sicherheitsverlust erlauben, wenn die Harness es durch eine abfangende Funktion mit begrenztem Puffer ersetzt: gefälschte Ergebnis-/Fehlermarker werden nicht wirksam, `file=` wird abgelehnt, und 50.000 Zeichen Ausgabe bleiben ohne Wirkung auf das Ergebnis. Beim T-C3-Recheck mit `Qwen2.5-1.5B-Instruct` blockierte die Sandbox danach nicht mehr: `single` erreichte 3/4 Checks (Qualität 0,75, 392 Tokens), `agentlab` 1/4 (Qualität 0,25, 1.738 Tokens, 4 Aufrufe, 1 `escalate_general`). Die verbleibenden Fehler sind Modelllogik (doppelte Bindestriche, falsche Leerzeichenbehandlung), keine Sandbox-Grenze. Das Entfernen eines Harness-Hindernisses legt also die eigentliche Modellqualität offen.
- **E-16:** Ein Seccomp-BPF-Filter per `prctl` stärkt die Namespace-Sandbox ohne neue Abhängigkeiten. In Iteration 9 eingeführt (117 Syscall-Namen, 249 BPF-Befehle auf x86_64); ein Review in Iteration 10 fand, dass `fchmodat2`, die xattr-Familie und Legacy-`utime`/`utimes`/`futimesat` fehlten (sie liefen nur in `EROFS`, nicht in `EPERM`), und ergänzte sie auf 127 gesperrte Namen + Schreibflag-Prüfung für `open`/`openat` (269 Befehle; aarch64 108 + `openat`, 225 Befehle, ungetestet). In der vollen Sandbox sind `Seccomp: 2` und `Seccomp_filters: 1` aktiv, Socket, `fork`, `exec`, Schreiben auf `/` und `/tmp` sowie `setxattr`/`fchmodat2`/`utime` scheitern mit `EPERM` (1), Lesen bleibt erlaubt. Die Namespace-Schicht allein liefert weiter `EROFS`/`ENETUNREACH` und beschreibbares `/tmp`. Overhead Iteration 10: Median +7,34 ms (67,40 → 74,74 ms, Faktor 1,109) je Code-Prüfung; Iteration 9 lag bei +13,16 ms (62,60 → 75,76 ms) – die Differenz ist VM-Last, nicht Filtergröße. Kompatibilität 1/1 in `off`/`auto`/`strict`, 141/141 Tests bestanden. Der Offline-Benchmark mit aktiver Seccomp-Sandbox (Iteration 10, 240 Records) bestätigt Erfolg, Qualität und Tokens der festen Policy (301,90 Tokens/Aufgabe; Code-Latenz 79,83 ms, Gesamtlatenz 18,31 / 3,65 ms – VM-abhängig). AppArmor (Kernel `Y`, kein Parser, Profil `unconfined`), cgroups (delegiertes Verzeichnis nicht schreibbar, cgroup2-Mount im User-Namespace verweigert) und Container (`docker`/`podman`/`bwrap`/`runc`/`systemd-run`/`firejail` fehlen) waren auf der VM nicht nutzbar; Dateien bleiben lesbar, Host-Ressourcen haben kein cgroup-Limit.

## 6. Offene Fragen

1. Wie verhält sich AgentLab mit größeren/gehosteten LLMs, mehr Wiederholungen und mehr Aufgaben? Der Lauf mit `Qwen2.5-1.5B-Instruct` (30 Aufgaben, 1 Wiederholung) ist ein erster Nachweis, keine belastbare Statistik.
2. Wie kann `general` inhaltlich geprüft werden (deterministische Rubric, Testfälle, Cross-Check), ohne dass Eskalation falsche Antworten als verifiziert durchlässt?
3. Bringt UCB-Prompt-Optimierung mit stochastischen Modellen messbare Qualitätsgewinne, oder dominiert Overfitting auf wenige Dev-Aufgaben?
4. Welche Kandidatenzahl und welcher Router-Score sind bei echten Kosten-/Latenzprofilen optimal? Wie kalibriert man die Budgetreservierung an echten Usage-Werten?
5. Wie zuverlässig ist der LLM-Planner bei mehrstufigen Abhängigkeiten und fehlerhaften JSON-Ausgaben in der Praxis? Wie verhindert man Überzerlegung einfacher Freitextaufgaben?
6. Wie schlägt sich AgentLab auf externen Benchmarks (z. B. SWE-bench Lite, GAIA), und wie hoch sind reale Kosten pro erfolgreicher Aufgabe?
7. Welche Speicherstrategie (Fehlersignaturen, lexikalische Suche, später Embeddings) verbessert die Übertragung auf neue Aufgaben messbar, ohne veraltete oder falsche Lehren zu injizieren? Die Nutzungsgewichtung ist implementiert, der Übertragungsgewinn mit echtem LLM ist offen.
8. Welche Härtung fehlt der Namespace+Seccomp-Sandbox noch? Auf der VM nicht nutzbar: AppArmor, cgroups und Container; offen bleiben Kernel-Härtung, cgroup-Limits und Dateisichtbarkeit (alle Dateien lesbar). Die `print`-Regel ist in Iteration 8 geklärt, Seccomp-BPF in Iteration 9 ergänzt und in Iteration 10 geprüft.
9. Welche Replanungsstrategien helfen bei echten LLM-Plänen (Teilresultat bewerten, Hilfsberechnung einfügen), und wann lohnt sich Replanung gegenüber einfachem Retry?

## 7. Quellen

1. AutoGen Paper: https://arxiv.org/abs/2308.08155
2. AutoGen COLM 2024: https://www.microsoft.com/en-us/research/publication/autogen-enabling-next-gen-llm-applications-via-multi-agent-conversation-framework/
3. AutoGen Repository (archiviert): https://github.com/microsoft/autogen
4. AutoGen → Microsoft Agent Framework: https://github.com/microsoft/autogen/discussions/7066
5. CrewAI Repository: https://github.com/crewAIInc/crewAI
6. CrewAI Crews/Flows: https://docs.crewai.com/en/concepts/crews
7. LangGraph Overview: https://docs.langchain.com/oss/python/langgraph/overview
8. LangGraph Graph API: https://docs.langchain.com/oss/python/langgraph/graph-api
9. MetaGPT: https://arxiv.org/abs/2308.00352
10. ChatDev ACL 2024: https://aclanthology.org/2024.acl-long.810.pdf
11. ChatDev Repository: https://github.com/OpenBMB/ChatDev
12. OpenHands ICLR 2025: https://proceedings.iclr.cc/paper_files/paper/2025/file/a4b6ad6b48850c0c331d1259fc66a69c-Paper-Conference.pdf
13. OpenHands Benchmarks: https://github.com/OpenHands/benchmarks
14. SWE-agent NeurIPS 2024: https://proceedings.neurips.cc/paper_files/paper/2024/file/5a7c947568c1b1328ccc5230172e1e7c-Paper-Conference.pdf
15. SWE-agent Repository: https://github.com/SWE-agent/SWE-agent
16. AFlow ICLR 2025: https://proceedings.iclr.cc/paper_files/paper/2025/hash/5492ecbce4439401798dcd2c90be94cd-Abstract-Conference.html
17. AFlow Repository: https://github.com/FoundationAgents/AFlow
18. DSPy: https://arxiv.org/abs/2310.03714
19. DSPy Optimizer Docs: https://dspy.ai/diving-deeper/choosing-an-optimizer/
20. Reflexion NeurIPS 2023: https://proceedings.neurips.cc/paper_files/paper/2023/file/1b44b878bb782e6954cd888628510e90-Paper-Conference.pdf
21. Voyager: https://arxiv.org/abs/2305.16291
22. Agentless: https://arxiv.org/abs/2407.01489
23. Agentless FSE 2025: https://dl.acm.org/doi/10.1145/3715754
24. Mixture-of-Agents: https://arxiv.org/abs/2406.04692
25. MoA Repository: https://github.com/togethercomputer/MoA
26. ReAct: https://arxiv.org/abs/2210.03629
27. Brittle Foundations of ReAct: https://arxiv.org/abs/2405.13966
28. AgentBench: https://arxiv.org/abs/2308.03688
29. AgentBench Repository: https://github.com/THUDM/AgentBench
30. SWE-bench: https://arxiv.org/abs/2310.06770
31. SWE-Bench+: https://arxiv.org/abs/2410.06992
32. Are Solved Issues Really Solved?: https://dl.acm.org/doi/full/10.1145/3744916.3764576
33. GAIA ICLR 2024: https://proceedings.iclr.cc/paper_files/paper/2024/file/25ae35b5b1738d80f1f03a8713e405ec-Paper-Conference.pdf
34. GAIA Dataset/Leaderboard: https://huggingface.co/datasets/gaia-benchmark/GAIA
35. Why Do Multi-Agent LLM Systems Fail? (NeurIPS 2025): https://proceedings.neurips.cc/paper_files/paper/2025/file/b1041e52d3be19f0a9bc491657488e4a-Paper-Datasets_and_Benchmarks_Track.pdf

Hinweis: Die URLs wurden aus dem Recherchebericht übernommen und nicht einzeln erneut abgerufen. Literaturzahlen sind berichtete Werte und keine eigenen Messungen.
