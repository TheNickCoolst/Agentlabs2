# Beispiele

Drei kleine, lokal und deterministisch laufbare Beispiele für die AgentLab-Bibliothek.
Jedes Skript nutzt ein temporäres Home und das Offline-Backend.

```bash
python3 examples/01_quickstart.py
python3 examples/02_multipart.py
python3 examples/03_code_checks.py
```

Erwartete Ausgaben stehen in `*.expected.txt`:

| Skript | Erwartete Ausgabe |
|---|---|
| `01_quickstart.py` | `97` |
| `02_multipart.py` | `part1=42 \| part2=word_count=3; sentence_count=1; longest_word=Agents` |
| `03_code_checks.py` | `status=completed` und die verifizierte `fibonacci`-Funktion |

Der Test `tests/test_examples.py` führt alle drei Skripte aus und vergleicht die Ausgabe exakt mit den `.expected.txt`-Dateien.
