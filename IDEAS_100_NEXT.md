# IDEAS_100_NEXT — 100 weitere Verbesserungen für AgentLab

Fortsetzung von `IDEAS_100.md` mit 100 neuen, konkreten Ideen. Jede Idee nennt eine
prüfbare Metrik. Regeln: nur Python-Standardbibliothek, kostenlos/lokal, deterministische
Verifikation, keine Behauptung ohne Messung. Status: `[x]` umgesetzt und getestet, `[ ]` offen.

## A — CLI und Bedienung (N-01 bis N-10)

- [x] **N-01 `status --status <status>`:** filtert die Aufgabenliste nach Status. Metrik: nur passende Status erscheinen, JSON bleibt Liste.
- [x] **N-02 `status --search <text>`:** sucht case-insensitiv im Zieltext, mit sicherem LIKE-Escaping. Metrik: `%`/`_` werden wörtlich gesucht.
- [x] **N-03 `trace --event-type <typ>`:** zeigt nur Ereignisse eines Typs. Metrik: Ereigniszahl passt zum Filter, Versuche bleiben sichtbar.
- [x] **N-04 `trace --subtask <id>`:** filtert Ereignisse und Versuche auf einen Teilschritt. Metrik: keine fremden Teilschritte in der Ausgabe.
- [x] **N-05 `usage [--days N] [--json]`:** zeigt Versuche, Tokens und Kosten gesamt, je Tag und je Modell. Metrik: Summen stimmen mit `attempts` überein.
- [x] **N-06 `queue list --sort id|updated|attempts`:** sortiert Jobs nach ID, Änderungszeit oder Versuchen. Metrik: Reihenfolge je Sortierung getestet.
- [x] **N-07 `queue add --goal-file <datei|->`:** liest das Ziel aus Datei oder stdin. Metrik: identischer Job wie mit `--goal`.
- [x] **N-08 `knowledge list --min-confidence X`:** filtert Wissenseinträge nach Mindestkonfidenz. Metrik: Einträge unter X fehlen, Bereich 0..1 validiert.
- [x] **N-09 `memory models --role <rolle>`:** filtert Modellstatistiken nach Rolle. Metrik: nur passende Rollen.
- [x] **N-10 Globale Option `--yes`:** überspringt Bestätigungen in Skripten. Metrik: ohne Flag bleibt Bestätigung aktiv.

## B — Queue und Betrieb (N-11 bis N-20)

- [x] **N-11 `queue work --idle-sleep S`:** Wartezeit bei leerer Queue statt sofortigem Ende. Metrik: kein Busy-Loop im Test.
- [x] **N-12 `queue list --has-error`:** zeigt nur Jobs mit Fehlertext. Metrik: SQL-Filter, Zähler stimmt.
- [x] **N-13 `queue retry --all-failed`:** reiht alle fehlgeschlagenen Jobs mit Bestätigung wieder ein. Metrik: Dry-Run zählt korrekt.
- [x] **N-14 Job-Label:** optionales `--label` für Gruppierung in Liste und Statistik. Metrik: Filter `--label` exakt.
- [x] **N-15 `queue stats --by-day`:** Jobs je Erstellungstag. Metrik: Summe entspricht Gesamtzahl.
- [x] **N-16 Lease-Verlauf in `queue list --verbose`:** letzter Owner und Ablaufzeit sichtbar. Metrik: abgelaufene Lease klar markiert.
- [x] **N-17 `queue cancel --all-queued`:** bricht alle wartenden Jobs ab. Metrik: laufende/done Jobs unberührt.
- [x] **N-18 `queue purge --dry-run --json`:** maschinenlesbare Purge-Vorschau. Metrik: gleiche Zahlen wie Textmodus.
- [x] **N-19 `agentlab db vacuum`:** kompaktiert SQLite nach Bestätigung. Metrik: Dateigröße sinkt oder bleibt gleich, Integrität ok.
- [x] **N-20 `agentlab db export <json>`:** exportiert Aufgaben/Jobs als JSON-Snapshot. Metrik: Roundtrip-Import möglich.

## C — Verifier und Tools (N-21 bis N-30)

- [x] **N-21 Statistik-Verifier:** Varianz, Standardabweichung und Perzentile. Metrik: Toleranzvergleich exakt.
- [x] **N-22 CSV-Tabellen-Verifier:** Zeilen, Spalten, Summen und Filter auf CSV-Text. Metrik: Parser ohne Abhängigkeiten.
- [x] **N-23 Regex-Such-Verifier:** Muster finden, zählen, ersetzen mit Längenlimit. Metrik: ReDoS-Schutztest.
- [x] **N-24 Einheiten mit Präfixen:** µs, ms, MB, GB und Zeitumrechnung. Metrik: neue Testfälle 100 %.
- [x] **N-25 Datum mit Zeitzonen:** UTC-Offset-Differenz in Stunden. Metrik: ISO-Parsing testet Sommer/Winter.
- [x] **N-26 Prozent mit Zinseszins:** Jahreszins mit Zinseszins. Metrik: Formel gegen Handrechnung.
- [x] **N-27 Hash-Verifier:** SHA-256/CRC32 eines Textes prüfen. Metrik: bekannte Testvektoren.
- [x] **N-28 Sortier-Verifier:** sortierte Liste und Median-Bestimmung. Metrik: Duplikate und negative Werte.
- [x] **N-29 Verifier-Diagnose `verify`:** führt einen Einzelcheck per CLI aus. Metrik: Exit-Code wie Test.
- [x] **N-30 Verifier-Fehlertext kompakt:** nur erwartete/erhaltene Zeile für Retry. Metrik: Prompt-Tokens sinken im Test.

## D — Gedächtnis und Lernen (N-31 bis N-40)

- [x] **N-31 `memory lessons --sort decayed|raw`:** wählt sichtbare Sortierung. Metrik: gleiche Reihenfolge wie Store.
- [x] **N-32 `memory export <json>`:** exportiert Lehren und Fehlermuster. Metrik: Import validiert Format.
- [x] **N-33 `memory import <json>`:** fügt Lehren ohne Duplikate hinzu. Metrik: doppelter Import ist idempotent.
- [x] **N-34 Wissens-Tags:** `knowledge list --tag` filtert nach Tags. Metrik: Tags überleben Export/Import.
- [x] **N-35 Wissens-Konflikte:** gleiche Keys mit abweichendem Inhalt markieren. Metrik: Konfliktliste im CLI.
- [x] **N-36 Lehren-Budget:** hartes Zeichenlimit für injizierte Lehren. Metrik: Prompt überschreitet Limit nie.
- [x] **N-37 Lexikalische Lehrensuche:** Fehlerbegriffe im Text suchen statt nur nach Art. Metrik: relevante Lehre in Top 3.
- [x] **N-38 Episoden kürzen:** gespeicherte Episoden auf 300 Zeichen begrenzen. Metrik: Knowledge-Größe sinkt.
- [x] **N-39 Reparaturmuster-Statistik:** Erfolge je Reparaturstrategie zählen. Metrik: CLI zeigt Häufigkeit.
- [x] **N-40 Wissens-Audit:** Löschungen mit Grund im Ereignisprotokoll. Metrik: Event enthält Grund und Schlüssel.

## E — Budget und Modelle (N-41 bis N-50)

- [x] **N-41 `usage --cost-per-day`:** Kostenverlauf als ASCII-Tabelle. Metrik: stimmt mit `usage --json` überein.
- [x] **N-42 Budgetwarnung bei 80 %:** Ereignis `budget_warning` ohne Abbruch. Metrik: nur einmal pro Task.
- [x] **N-43 Modell-Fallback-Kette:** bei nicht-wiederholbarem Fehler nächstes Profil versuchen. Metrik: ein Test mit zwei Fake-Backends.
- [x] **N-44 Modell-Healthcheck `models check`:** kurzer Aufruf pro Profil mit Latenz. Metrik: Fehler ohne Absturz.
- [x] **N-45 Preisprofile aus Env:** Konfiguration mehrerer Preisstufen. Metrik: Kostenschranke nutzt richtiges Profil.
- [x] **N-46 Tokenkalibrierung aus Online-Lauf:** Zeichenlängen in Online-Records speichern. Metrik: `calibrate_tokens.py` liefert `status: ok`.
- [x] **N-47 Schätzer-Version im Attempt:** Art der Tokenzählung protokollieren. Metrik: historische Records bleiben lesbar.
- [x] **N-48 Timeout-Fehler mit Dauer:** `TimeoutError` nennt Limit und vergangene Zeit. Metrik: Retry-Entscheidung ableitbar.
- [x] **N-49 Retry-Backoff:** kleine deterministische Wartezeit bei temporären Fehlern. Metrik: Test mit injizierter Uhr.
- [x] **N-50 Modellstatistiken mit CI:** Bootstrap-Intervall je Modell/Rolle. Metrik: Bericht zeigt Untergrenze/Obergrenze.

## F — Evaluation und Statistik (N-51 bis N-60)

- [x] **N-51 `benchmark --only <ids>`:** nur ausgewählte Aufgaben ausführen. Metrik: Teilbericht enthält genau diese IDs.
- [x] **N-52 Kategorie-CI:** Bootstrap-Intervalle je Kategorie getrennt. Metrik: Überlappung im Bericht sichtbar.
- [x] **N-53 Permutationstest:** p-Wert für Systemunterschiede mit Hinweis auf Mehrfachtests. Metrik: gleiche Daten, deterministischer Seed.
- [x] **N-54 Multi-Seed mit Wiederholungen:** `--seeds` und `--repeats` kombiniert. Metrik: Varianzbericht zählt alle Läufe.
- [x] **N-55 Benchmark-Zeitlimit:** pro Task und gesamt abbrechen statt hängen. Metrik: Abbruch in unter 2 s im Test.
- [x] **N-56 Teilbericht als JSONL:** eine Zeile pro Record. Metrik: gültige Zeilen, gleiche Anzahl.
- [x] **N-57 Freitext-Leakage-Check:** Antwort nicht in Aufgabenstellung. Metrik: Test schlägt bei Leak fehl.
- [x] **N-58 Kostenabweichung Online:** konfigurierte Preise gegen echte Usage prüfen. Metrik: Abweichung in Prozent im Bericht.
- [x] **N-59 Reproduzierbarkeitsmanifest:** Hashes von Code, Korpus und Ergebnissen. Metrik: `reproduce_check.py` erkennt Abweichung.
- [x] **N-60 Experiment-Archiv:** jede Iteration als JSON mit Hypothese/Änderung/Messwert. Metrik: Schema-Validierung im Test.

## G — Sicherheit und Robustheit (N-61 bis N-70)

- [x] **N-61 Pfadprüfung für Export/Import:** Zielpfade innerhalb erlaubter Grenzen? Metrik: `..`-Test klar dokumentiert.
- [x] **N-62 Secret-Maskierung in Fehlern:** API-Keys nie in Ausnahmen oder Logs. Metrik: Regex-Test mit Fake-Key.
- [x] **N-63 Sandbox-Test `O_TMPFILE`:** Escape-Muster mit temporären Dateien. Metrik: `EPERM` im Filtertest.
- [x] **N-64 Sandbox-Ausgabe ohne Host-Pfade:** Fehlermeldungen maskieren Pfade. Metrik: Regex-Test auf Maskierung.
- [x] **N-65 AST-Allowlist für Comprehensions:** sichere Beispiele erlauben, gefährliche sperren. Metrik: Exploit-Tests scheitern.
- [x] **N-66 Seeded `random` im Sandbox-Code:** reproduzierbare Zufallszahlen erlauben. Metrik: zwei Läufe gleiche Ausgabe.
- [x] **N-67 Maximale Wissensgröße:** Content-Länge hart begrenzen. Metrik: Import lehnt zu große Einträge ab.
- [x] **N-68 JSON-Import-Limit:** maximale Dateigröße für Importe. Metrik: zu große Datei scheitert schnell.
- [x] **N-69 SQLite-Lock-Timeout konfigurierbar:** Env-Wert für `busy_timeout`. Metrik: ungültiger Wert wird abgelehnt.
- [x] **N-70 Crash-Test für Backup:** Backup während laufender Transaktion. Metrik: Backup besteht `quick_check`.

## H — Planung und Engine (N-71 bis N-80)

- [x] **N-71 `plan show <task_id>`:** ASCII-DAG mit Status und Abhängigkeiten. Metrik: Topologie korrekt.
- [x] **N-72 `run --dry-run`:** Plan und Schätzung ohne Modellaufruf. Metrik: 0 Modellaufrufe.
- [x] **N-73 Plan-Hash im Checkpoint:** Hash bei jedem Resume prüfen. Metrik: manipuliertes JSON wird erkannt.
- [x] **N-74 Teilergebnis-Cache:** gleiche Teilschritte per Hash wiederverwenden. Metrik: Tokenersparnis bei Wiederholung.
- [x] **N-75 Dynamische Parallelität:** Breite bei Fehlern/Latenz anpassen. Metrik: kontrollierter Vergleich.
- [x] **N-76 Sichtbare Retry-Gründe im Trace:** Feedbackgrund als Event. Metrik: Trace nennt erwartet/erhalten.
- [x] **N-77 Stop bei nicht-wiederholbarem Fehler:** sofort `failed`, keine Extra-Aufrufe. Metrik: 0 Verschwendung im Test.
- [x] **N-78 Plan-Reparatur-Historie:** Strategie und Erfolg je Signatur zählen. Metrik: `memory`-Ausgabe zeigt Quote.
- [x] **N-79 Seeds im Attempt:** Seed-Herkunft protokollieren. Metrik: identischer Seed reproduziert Antwort.
- [x] **N-80 Task-Tags:** Tags für Filter in `status`. Metrik: `status --tag` exakt.

## I — Entwicklerwerkzeuge und Tests (N-81 bis N-90)

- [ ] **N-81 Property-Tests für Rechner:** 1000 Zufallsausdrücke gegen Python-Vergleich. Metrik: keine Abweichung.
- [ ] **N-82 Fuzz-Test für Planner:** zufällige Texte und tiefe Nummerierungen. Metrik: nur `PlanValidationError`/Erfolg.
- [ ] **N-83 Ressourcenprofil je Verifier:** CPU/Peak-RSS messen. Metrik: Bericht im Benchmark-JSON.
- [ ] **N-84 Testabdeckung als HTML:** `trace`-basierte Abdeckung ohne Zusatzpaket. Metrik: Bericht zeigt fehlende Zeilen.
- [ ] **N-85 `make test`-Ziel:** ein Befehl für Tests und Benchmark. Metrik: Exit-Code korrekt.
- [ ] **N-86 Pre-Commit-Hook-Skript:** prüft Tests und `SOURCE_CODE.md`. Metrik: absichtlicher Fehler blockiert.
- [ ] **N-87 Changelog aus Commits:** `scripts/changelog.py` erzeugt Markdown. Metrik: deterministisch bei gleichem Log.
- [ ] **N-88 Doku-Linkprüfer:** alle relativen Markdown-Links prüfen. Metrik: toter Link lässt Test scheitern.
- [ ] **N-89 Beispiel-Suite `examples/`:** drei lauffähige Beispiele mit erwarteter Ausgabe. Metrik: Test führt sie aus.
- [ ] **N-90 Schema-Test für Benchmark-JSON:** Schlüssel und Typen validieren. Metrik: fehlender Schlüssel scheitert.

## J — Produkt und Workflows (N-91 bis N-100)

- [ ] **N-91 Batch-Datei für Aufgaben:** mehrere Ziele aus JSONL in die Queue. Metrik: ein Job pro Zeile, Duplikate dedupliziert.
- [ ] **N-92 Aufgaben-Vorlagen:** gespeicherte Prompt-Vorlagen mit Platzhaltern. Metrik: `run --template` ersetzt Variablen.
- [ ] **N-93 Export als Markdown-Bericht:** Task mit Trace und Antwort als Datei. Metrik: Bericht enthält Antwort und Status.
- [ ] **N-94 Vergleich zweier Tasks:** Diff von Antworten, Tokens und Verifikation. Metrik: Ausgabe zeigt Unterschiede.
- [ ] **N-95 Watch-Modus für Ziele:** beobachtet Datei und reiht Änderungen ein. Metrik: eine Änderung erzeugt einen Job.
- [ ] **N-96 Zeitplaner:** `queue schedule --at` verschiebt Ausführung. Metrik: Job bleibt bis zur Zeit `queued`.
- [ ] **N-97 Webhook-Benachrichtigung:** optionaler POST bei Job-Ende. Metrik: Fake-Server erhält ein Ereignis, Fehler blockieren nicht.
- [ ] **N-98 Aufgaben-Archiv-Export:** alte Tasks als JSONL archivieren. Metrik: Roundtrip-Import erhält IDs.
- [ ] **N-99 Projekt-Profile:** mehrere Budget-/Policy-Profile pro Home. Metrik: Profile isolieren Werte.
- [ ] **N-100 Schnellstart-Assistent:** `agentlab quickstart` richtet Home ein und zeigt ersten Lauf. Metrik: idempotent und offline lauffähig.
