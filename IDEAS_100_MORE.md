# IDEAS_100_MORE — 100 weitere Verbesserungen für AgentLab

Dritte Runde nach `IDEAS_100.md` und `IDEAS_100_NEXT.md` mit 100 neuen, konkreten
Ideen (M-01 bis M-100). Jede Idee nennt eine prüfbare Metrik. Regeln: nur
Python-Standardbibliothek, kostenlos/lokal, deterministische Verifikation, keine
Behauptung ohne Messung. Status: `[x]` umgesetzt und getestet, `[ ]` offen.

## A — Cloud, CI und Automatisierung (M-01 bis M-10)

- [x] **M-01 Auto-Code-Testing in der Cloud:** CI führt die Testsuite auf jeder unterstützten Python-Version (3.10 bis 3.13) als Matrix `python-compat` aus; tomllib-Tests werden auf 3.10 übersprungen. Metrik: `tests/test_ci_workflow.py` prüft Trigger, Pflicht-Check-Namen und Matrix gegen `requires-python`; Suite grün auf 3.10, 3.11, 3.12 und 3.13.
- [ ] **M-02 Coverage-Artefakt in CI:** `coverage xml` erzeugen und als Artefakt hochladen. Metrik: Artefakt in jedem Lauf, Zeilenreport abrufbar.
- [ ] **M-03 Zeitlimit je Testmodul:** Testsuite in Module splitten und je Modul ein Zeitbudget setzen. Metrik: hängendes Modul bricht in unter 60 s ab.
- [ ] **M-04 Benchmark-Smoke in CI:** `make test` im Cloud-Lauf ausführen. Metrik: Exit-Code 0 und Laufzeit unter 5 min.
- [ ] **M-05 Wöchentlicher Fuzz-Lauf:** geplanter Lauf mit 10 Seeds für die Fuzz-Tests. Metrik: 0 Abstürze über 10 Seeds.
- [ ] **M-06 Flaky-Erkennung:** Suite zweimal in wechselnder Reihenfolge laufen lassen und Unterschiede melden. Metrik: Liste instabiler Tests leer.
- [ ] **M-07 Testdauer-Budget:** Tests über 1 s markieren und Gesamtlaufzeit begrenzen. Metrik: Gesamtlauf unter 30 s lokal.
- [ ] **M-08 CI-Cache für Abhängigkeiten:** Pip- und Coverage-Cache aktivieren. Metrik: Installationszeit sinkt messbar.
- [ ] **M-09 PR-Testkommentar:** Ergebnis nur bei Fehlschlag als PR-Kommentar schreiben. Metrik: ein Kommentar je Fehlschlag, keiner bei Erfolg.
- [ ] **M-10 Release-Workflow:** Tag baut Wheel und führt Tests aus. Metrik: Wheel aus Tag reproduzierbar, Hash stabil.

## B — Verifier und Tools (M-11 bis M-20)

- [ ] **M-11 JSON-Pointer-Verifier:** Werte aus JSON per Pointer prüfen. Metrik: gültige und fehlende Pointer getestet.
- [ ] **M-12 Basiskodierung-Verifier:** Base64/Hex/URL-Codierung prüfen. Metrik: bekannte Testvektoren stimmen.
- [ ] **M-13 Differenz-Verifier:** zwei Texte vergleichen und Zeilenunterschiede zählen. Metrik: Zählung exakt.
- [ ] **M-14 Wochentagsarithmetik:** Datum plus N Tage mit Wochentag. Metrik: Schaltjahr-Fälle getestet.
- [ ] **M-15 Temperaturumrechnung:** Celsius/Kelvin/Fahrenheit mit Dimensionstest. Metrik: Rundungstoleranz exakt.
- [ ] **M-16 Statistik-Modus:** häufigster Wert und Spannweite zusätzlich zu Mittel/Median. Metrik: Duplikate und negative Werte.
- [ ] **M-17 CSV-Filter-Verifier:** Zeilen nach Spaltenwert filtern und summieren. Metrik: Parser ohne Abhängigkeiten.
- [ ] **M-18 Regex-Capture-Verifier:** benannte Gruppen zurückgeben. Metrik: fehlende Gruppe ergibt klaren Fehler.
- [ ] **M-19 Toleranz konfigurierbar:** relative/absolute Toleranz je Verifier. Metrik: Grenzfälle getestet.
- [ ] **M-20 Fehlerhinweise auf Deutsch:** Verifier-Fehler nennen erwartete Form. Metrik: Prompt-Tokens sinken im Test.

## C — Engine und Planung (M-21 bis M-30)

- [ ] **M-21 Teilschritt-Zeitlimit:** Zeitbudget je Teilschritt mit Abbruch. Metrik: eine Zeitüberschreitung stoppt nur diesen Schritt.
- [ ] **M-22 Planner-Schema-Version:** Schemafeld im Plan mitführen. Metrik: alte Checkpoints bleiben lesbar.
- [ ] **M-23 Zyklusdiagnose:** DAG-Fehler nennen den Zykluspfad. Metrik: Pfad in der Fehlermeldung.
- [ ] **M-24 Prompt-Strategie-Wechsel bei Retry:** zweite Strategie nach erstem Fehlschlag. Metrik: kontrollierter Vergleich.
- [ ] **M-25 Abbruch zwischen Retries:** Kooperatives Cancel vor jedem Retry prüfen. Metrik: 0 Modellaufrufe nach Cancel.
- [ ] **M-26 Cache-Schlüssel mit Policy:** Teilergebnis-Cache policy-abhängig. Metrik: falsche Treffer = 0.
- [ ] **M-27 Resume-Zusammenfassung:** Kurzbericht über erledigte und offene Teilschritte. Metrik: Zählung stimmt mit Plan überein.
- [ ] **M-28 Parallele Breite je Kategorie:** Breite pro Aufgabentyp begrenzen. Metrik: Konfiguration wirkt im Test.
- [ ] **M-29 Checkpoint-Kompaktierung:** alte Checkpoints nach Abschluss entfernen. Metrik: DB-Größe sinkt kontrolliert.
- [ ] **M-30 Verifier-Vorschau im Dry-Run:** Dry-Run nennt zuständigen Verifier. Metrik: Ausgabe enthält Verifiernamen.

## D — Gedächtnis und Wissen (M-31 bis M-40)

- [ ] **M-31 Lehren-Ablaufdatum:** harte TTL für Lehren nach Tagen. Metrik: abgelaufene Lehre fehlt im Prompt.
- [ ] **M-32 Semantische Deduplizierung:** ähnliche Lehren per Hash-Embedding zusammenführen. Metrik: Duplikate sinken.
- [ ] **M-33 Konflikt-Auflösung wählbar:** neueste oder häufigste Version gewinnt. Metrik: Regel getestet.
- [ ] **M-34 Wissens-Namespace je Profil:** Einträge pro Profil trennen. Metrik: Profile sehen sich nicht.
- [ ] **M-35 Wissens-Export als CSV:** Filter und Tags als CSV exportieren. Metrik: Roundtrip ohne Verlust.
- [ ] **M-36 TF-IDF-Lehrensuche:** Rangfolge mit IDF statt nur Termfrequenz. Metrik: relevante Lehre in Top 3.
- [ ] **M-37 Episoden-Tags:** Episoden mit Tags versehen. Metrik: Filter liefert nur passende Tags.
- [ ] **M-38 Speicherbericht:** Größe je Tabelle in `memory stats`. Metrik: Zahlen aus `sqlite_master` stimmen.
- [ ] **M-39 Vergessen mit Dry-Run:** `memory forget --dry-run` zeigt Treffer. Metrik: keine Löschung im Dry-Run.
- [ ] **M-40 Audit-Export:** Lösch- und Konfliktereignisse als JSONL. Metrik: gültige Zeilen, gleiche Anzahl.

## E — Budget und Modelle (M-41 bis M-50)

- [ ] **M-41 Kostenlimit je Modell:** Obergrenze pro Profilname. Metrik: Pause vor dem Aufruf.
- [ ] **M-42 Prompt-Cache:** identische Prompts offline wiederverwenden. Metrik: Tokens sinken bei Wiederholung.
- [ ] **M-43 Schätzer v2:** Kalibrierung je Aufgabentyp. Metrik: mittlerer Fehler sinkt.
- [ ] **M-44 Retry-Budget:** maximale Retry-Kosten je Task. Metrik: Abbruch vor Überschreitung.
- [ ] **M-45 Budgetbericht je Kategorie:** Ausgaben je Aufgabentyp. Metrik: Summe entspricht `usage`.
- [ ] **M-46 Warnschwellen konfigurierbar:** `budget_warning` bei frei wählbarem Prozentwert. Metrik: nur einmal pro Task.
- [ ] **M-47 Preistabelle aktualisieren:** `models prices --set`. Metrik: Kostenschranke nutzt neuen Wert.
- [ ] **M-48 Kontextlängen-Guard:** Prompt länger als Kontextlimit blockieren. Metrik: Fehler vor dem Aufruf.
- [ ] **M-49 Streaming-Adapter:** OpenAI-kompatibles Streaming lesen. Metrik: gleiche Antwort wie ohne Streaming.
- [ ] **M-50 Healthcheck-Matrix:** `models check` für alle Profile in einer Tabelle. Metrik: Fehler ohne Absturz.

## F — Evaluation und Statistik (M-51 bis M-60)

- [ ] **M-51 Multi-Seed je Kategorie:** Varianzbericht pro Kategorie. Metrik: CI je Kategorie im Bericht.
- [ ] **M-52 Kosten je Erfolg:** Kosten geteilt durch gelöste Aufgaben. Metrik: Kennzahl in Summary.
- [ ] **M-53 pass@k:** k unabhängige Versuche, mindestens ein Erfolg. Metrik: Formel gegen Handrechnung.
- [ ] **M-54 Bootstrap über Kategorien:** Cluster-Bootstrap mit Kategoriegewichten. Metrik: deterministischer Seed.
- [ ] **M-55 Benchmark-Teilmenge in CI:** fester Smallsatz im Cloud-Lauf. Metrik: Laufzeit unter 30 s.
- [ ] **M-56 Vergleich als HTML:** `--compare` als HTML-Bericht. Metrik: Regressionen rot markiert.
- [ ] **M-57 Kalibrierungsfehlerbericht:** mittlerer absoluter Fehler je Kategorie. Metrik: Zahl im Bericht.
- [ ] **M-58 Online-/Offline-Drift:** Abweichung der Erfolgsquote melden. Metrik: Prozentwert im Bericht.
- [ ] **M-59 Latenz-Regressionsgate:** Vergleich schlägt bei über 20 % Latenzanstieg an. Metrik: Exit 1 im Test.
- [ ] **M-60 Korpus-Linter:** doppelte IDs, leere Erwartungen und unbekannte Verifier melden. Metrik: absichtlicher Fehler scheitert.

## G — Sicherheit und Robustheit (M-61 bis M-70)

- [ ] **M-61 aarch64-Seccomp-Test:** Filtertabelle auf aarch64 prüfen. Metrik: Escape-Tests scheitern dort wie auf x86_64.
- [ ] **M-62 Secret-Scan der Sandbox-Ausgabe:** API-Keys in Ausgabe maskieren. Metrik: Fake-Key niemals sichtbar.
- [ ] **M-63 Symlink-Escape-Test:** Symlink auf Host-Datei lesen verboten. Metrik: Zugriff scheitert.
- [ ] **M-64 Speicherlimit-Test:** 256-MiB-Limit wirft MemoryError statt OOM-Kill. Metrik: Test in unter 2 s.
- [ ] **M-65 Audit-Log für kritische Befehle:** Löschen, Purge und Vacuum mit Grund protokollieren. Metrik: Event mit Zeit und Argumenten.
- [ ] **M-66 Sandbox-Bericht als JSON:** `doctor --sandbox-probe --json` mit allen Feldern. Metrik: Schema-Test.
- [ ] **M-67 Allowlist-Policy-Datei:** erlaubte Module in `agentlab.toml` konfigurierbar. Metrik: strengere Policy blockt Import.
- [ ] **M-68 Zeitlimit für Regex:** Verifier-Regex mit Timeout. Metrik: ReDoS-Test bricht ab.
- [ ] **M-69 Import-Größenlimit je Format:** JSONL/CSV eigene Limits. Metrik: zu große Datei scheitert vor dem Parsen.
- [ ] **M-70 Fuzz-Seed-Korpus:** bekannte Crash-Seeds als Regressionstest. Metrik: alle Seeds laufen grün.

## H — CLI und Bedienung (M-71 bis M-80)

- [ ] **M-71 `agentlab test`-Befehl:** einzelne Verifier-Beispiele ausführen. Metrik: Exit-Code wie Test.
- [ ] **M-72 `--explain` für Pläne:** Begründung der Zerlegung anzeigen. Metrik: Ausgabe nennt Regel je Teilschritt.
- [ ] **M-73 `config lint`:** Konfigurationsdatei prüfen und Fehler erklären. Metrik: gültige Datei Exit 0, ungültige Exit 1.
- [ ] **M-74 Fortschrittsanzeige:** nur auf TTY und nie in JSON. Metrik: JSON byte-gleich.
- [ ] **M-75 Fehlersuche-Vorschläge:** `agentlab hints <fehlertext>` schlägt Befehle vor. Metrik: bekannte Fehler liefern Treffer.
- [ ] **M-76 Alias-Befehle:** `agentlab st` als Abkürzung für `status`. Metrik: gleiche Ausgabe wie Langform.
- [ ] **M-77 Dynamische Completion:** Vervollständigung nutzt echte Befehlsliste. Metrik: Parser und Ausgabe stimmen überein.
- [ ] **M-78 Manpage-Generator:** `agentlab man` erzeugt AsciiDoc/Markdown. Metrik: alle Befehle enthalten.
- [ ] **M-79 Farbfreie Ausgabe erzwingen:** `NO_COLOR` in allen Pfaden. Metrik: keine Steuerzeichen.
- [ ] **M-80 Kurzbefehle für Queue:** `queue ls`, `queue rm` als Aliasse. Metrik: gleiche Wirkung wie Langform.

## I — Queue und Betrieb (M-81 bis M-90)

- [ ] **M-81 Queue-Metriken-Export:** Prometheus-Textformat für Jobzähler. Metrik: Format testbar.
- [ ] **M-82 Job-Abhängigkeiten:** ein Job startet erst nach einem anderen. Metrik: Reihenfolge im Test.
- [ ] **M-83 Rate-Limit für Worker:** maximale Jobstarts pro Minute. Metrik: Zähler begrenzt korrekt.
- [ ] **M-84 Retry-Zeitplan:** exponentieller Backoff je Job. Metrik: Zeitpunkte mit injizierter Uhr.
- [ ] **M-85 Lease-Metriken:** aktive und abgelaufene Leases in `queue stats`. Metrik: Zählung stimmt.
- [ ] **M-86 Daemon-Soak-Test:** kurzer Dauerbetrieb mit Reports. Metrik: keine Speicherzunahme über N Runden.
- [ ] **M-87 Prioritäten in Statistik:** Verteilung je Priorität. Metrik: Summe entspricht Gesamtzahl.
- [ ] **M-88 Dead-Letter-Liste:** `queue dead-letter` zeigt endgültig Fehlgeschlagene. Metrik: nur `failed` mit Grund.
- [ ] **M-89 Graceful Shutdown-Budget:** Worker beendet laufenden Job sauber bis Frist. Metrik: kein verwaister Lease.
- [ ] **M-90 Queue-Watch-Zusammenfassung:** kompakter Statusbalken für Skripte. Metrik: eine Zeile, korrekte Zahlen.

## J — Doku, Paket und Produkt (M-91 bis M-100)

- [ ] **M-91 Architekturdiagramm-Generator:** ASCII-Diagramm aus Modulen. Metrik: deterministische Ausgabe.
- [ ] **M-92 API-Referenz aus Docstrings:** `scripts/api_docs.py` erzeugt Markdown. Metrik: alle öffentlichen Funktionen enthalten.
- [ ] **M-93 Changelog aus PR-Labels:** Kategorien aus Conventional Commits. Metrik: deterministisch bei gleichem Log.
- [ ] **M-94 Quickstart-Test:** Tutorial-Befehle in frischem Home ausführen. Metrik: Exit 0, unter 10 s.
- [ ] **M-95 Wheel-Smoke-Test:** Wheel bauen, installieren, `agentlab --version` prüfen. Metrik: Exit 0 in CI.
- [ ] **M-96 Beispiel-Suite erweitern:** je ein Beispiel für Verifier, Queue und Memory. Metrik: erwartete Ausgabe stimmt.
- [ ] **M-97 Python-3.10-Hinweis in Doku:** tomllib-Funktion ab 3.11 dokumentieren. Metrik: Linkprüfung ok.
- [ ] **M-98 SECURITY.md:** Meldeweg für Schwachstellen. Metrik: Datei vorhanden und in README verlinkt.
- [ ] **M-99 CONTRIBUTING.md:** Test- und PR-Regeln kompakt. Metrik: Linkprüfung ok.
- [ ] **M-100 Release-Checkliste:** Skript prüft Tests, Manifest und Changelog vor Tag. Metrik: fehlender Schritt Exit 1.
