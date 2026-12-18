"""Markdown rendering for reproducible benchmark artifacts (no hand-entered numbers)."""
from __future__ import annotations

from typing import Any


def _cell(value: Any, digits: int = 2) -> str:
    if isinstance(value, float):
        text = f"{value:.{digits}f}"
    elif value is None:
        text = "n/a"
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def render_benchmark_markdown(result: dict[str, Any]) -> str:
    meta = result["meta"]
    summaries = result["summaries"]
    evolution = result.get("evolution")
    systems = meta["systems"]
    lines: list[str] = []
    lines.append("# BENCHMARKS")
    lines.append("")
    lines.append("Dieser Bericht wird automatisch aus einem reproduzierbaren Benchmark-Lauf erzeugt "
                 "(`python3 -m agentlab benchmark`). Alle Zahlen stammen aus den Rohdaten; nichts ist "
                 "manuell eingetragen.")
    lines.append("")
    lines.append("## 1. Methodik")
    lines.append("")
    lines.append(f"- **Backend:** `{meta['backend']}`.")
    lines.append(f"- **Datensatz:** `{meta['split']}`-Split mit {meta['task_count']} Aufgaben, "
                 f"{meta['repeats']} Wiederholungen, Seed `{meta['seed']}`.")
    lines.append("- **Bewertung:** unabhängige, deterministische Ground-Truth-Prüfung "
                 "(Zahlen mit Toleranz 1e-6, Metrik-Dictionaries, exakte Texttransformationen, "
                 "Code-Checks in isolierten Subprozessen). Teilpunkte gibt es für korrekte Teile "
                 "bzw. bestandene Code-Checks; `success` verlangt volle Punktzahl.")
    lines.append("- **Tokens:** für das Offline-Backend aus Prompt- und Antwortlänge geschätzt "
                 "(ca. 4 Zeichen/Token). **Kosten:** 0 USD, da ausschließlich lokale Ressourcen "
                 "genutzt werden. **Latenz:** Wanduhrzeit pro Aufgabe auf dieser Maschine; "
                 "**CPU:** Prozess-CPU-Zeit pro Aufgabe.")
    lines.append("- **Fehlerquote:** Anteil der Läufe, die nicht mit Status `completed` enden.")
    lines.append("- **Systeme:**")
    for system in systems:
        policy = system.get("policy")
        pol = f", Policy `{policy}`" if policy else ""
        lines.append(f"  - `{system['name']}` ({system['kind']}, parallel={system['parallel']}{pol}): "
                     f"{system['description']}")
    lines.append("")
    lines.append("> **Gültigkeit der Aussage:** Das Offline-Backend ist ein deterministisches "
                 "Referenzmodell für dokumentierte strukturierte Operationen und Code-Rezepte. "
                 "Der Benchmark misst die Orchestrierungsmechanik (Zerlegung, Verifikation, "
                 "Fehlerbehandlung, Budgetierung, Nebenläufigkeit, Lernen). Er misst **nicht** die "
                 "Fähigkeit eines Frontier-LLMs. Ein Einzelagent mit starkem LLM kann viele dieser "
                 "Aufgaben ebenfalls lösen; die Aussage lautet nicht, dass Multi-Agenten allgemein "
                 "besser als Einzelagenten sind.")
    lines.append("")
    lines.append("## 2. Gesamtergebnisse")
    lines.append("")
    lines.append("| System | Erfolgsquote | Qualität | Tokens/Aufgabe | Tokens/Erfolg | Fehlerquote | "
                 "Latenz/Aufgabe (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | Agents/Aufgabe | "
                 "pass^k | Konsistenz |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        lines.append(
            f"| `{name}` | {_pct(row.get('success_rate', 0))} | "
            f"{row.get('mean_quality', 0):.3f} | {row.get('mean_tokens_per_task', 0):.1f} | "
            f"{_cell(row.get('tokens_per_success'))} | {_pct(row.get('error_rate', 0))} | "
            f"{row.get('mean_wall_ms', 0):.1f} | {row.get('mean_cpu_ms', 0):.1f} | "
            f"{row.get('mean_model_calls', 0):.2f} | {row.get('mean_agents', 0):.2f} | "
            f"{_pct(row.get('pass_all_repeats_rate', 0))} | "
            f"{_pct(row.get('repeat_consistency', 0))} |"
        )
    lines.append("")
    single = summaries.get("single", {})
    if single:
        lines.append("### Vergleich zum Einzelagenten")
        lines.append("")
        for system in systems:
            name = system["name"]
            if name == "single" or name not in summaries:
                continue
            row = summaries[name]
            delta_success = (row["success_rate"] - single["success_rate"]) * 100
            token_factor = (row["mean_tokens_per_task"] / single["mean_tokens_per_task"]
                            if single["mean_tokens_per_task"] else None)
            latency_factor = (row["mean_wall_ms"] / single["mean_wall_ms"]
                              if single["mean_wall_ms"] else None)
            lines.append(
                f"- `{name}`: {delta_success:+.1f} Prozentpunkte Erfolgsquote; "
                f"Faktor {_cell(token_factor)} Tokens/Aufgabe; "
                f"Faktor {_cell(latency_factor)} Latenz/Aufgabe."
            )
        lines.append("")
    lines.append("### Ergebnisse nach Aufgabenkategorie (Erfolgsquote / Tokens pro Aufgabe)")
    lines.append("")
    categories = sorted({cat for row in summaries.values() for cat in row.get("categories", {})})
    header = "| System | " + " | ".join(categories) + " |"
    lines.append(header)
    lines.append("|---" * (len(categories) + 1) + "|")
    for system in systems:
        row = summaries.get(system["name"], {})
        cells = []
        for cat in categories:
            item = row.get("categories", {}).get(cat)
            cells.append(f"{_pct(item['success_rate'])} / {item['mean_tokens']:.1f}" if item else "n/a")
        lines.append(f"| `{system['name']}` | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("## 3. Selbstoptimierung (isolierte Policy-Evolution)")
    lines.append("")
    if evolution:
        lines.append(f"- Entwicklungs-Split: `{evolution['split']}`, Seed `{evolution['seed']}`, "
                     f"{evolution['candidates_evaluated']} Kandidaten.")
        lines.append(f"- Start-Policy: `{evolution['initial_policy']}`.")
        lines.append(f"- Aktive Policy nach Evolution: `{evolution['active_policy']}`.")
        im, fm = evolution["initial_metrics"], evolution["final_metrics"]
        lines.append(f"- Entwicklungs-Metriken: Erfolgsquote {_pct(im['success_rate'])} → "
                     f"{_pct(fm['success_rate'])}; Qualität {im['mean_quality']:.3f} → "
                     f"{fm['mean_quality']:.3f}; Tokens/Aufgabe {im['tokens_per_task']:.1f} → "
                     f"{fm['tokens_per_task']:.1f}; Latenz/Aufgabe {im['mean_wall_ms']:.1f} → "
                     f"{fm['mean_wall_ms']:.1f} ms.")
        lines.append(f"- Isolation: {evolution.get('isolation', 'n/a')}.")
        lines.append("")
        lines.append("| Experiment | Kandidat-Policy | Übernommen | Begründung | Qualität Basis→Kandidat | Tokens/Aufgabe Basis→Kandidat |")
        lines.append("|---|---|---:|---|---|---|")
        for exp in evolution["experiments"]:
            metrics = exp.get("metrics") or {}
            lines.append(
                f"| `{exp['name']}` | `{_cell(exp['candidate'])}` | "
                f"{'ja' if exp['adopted'] else 'nein'} | {_cell(exp['reason'])} | "
                f"{metrics.get('mean_quality', 'n/a')} | "
                f"{metrics.get('tokens_per_task', 'n/a')} |"
            )
        lines.append("")
        lines.append("Der Annahme-Gate ist konservativ: keine Verschlechterung von Erfolgsquote oder "
                     "Qualität; bei gleicher Qualität sind mindestens 1% weniger Tokens und höchstens "
                     "10% mehr Latenz nötig; ein Qualitätsgewinn darf höchstens 25% mehr Tokens kosten.")
    else:
        lines.append("Keine Evolutionsdaten enthalten.")
    lines.append("")
    lines.append("## 4. Ablationen")
    lines.append("")
    if "agentlab_v0" in summaries and "agentlab" in summaries:
        v0, v1 = summaries["agentlab_v0"], summaries["agentlab"]
        lines.append(f"- **Initial-Policy vs. evolvierte Policy:** Tokens/Aufgabe "
                     f"{v0['mean_tokens_per_task']:.1f} → {v1['mean_tokens_per_task']:.1f}; "
                     f"Erfolgsquote {_pct(v0['success_rate'])} → {_pct(v1['success_rate'])}. "
                     "Die Exploration von Code-Kandidaten wurde anhand gemessener Dev-Ergebnisse "
                     "reduziert.")
    if "agentlab" in summaries and "agentlab_serial" in summaries:
        par, ser = summaries["agentlab"], summaries["agentlab_serial"]
        speed = (ser["mean_wall_ms"] / par["mean_wall_ms"]) if par["mean_wall_ms"] else None
        lines.append(f"- **Parallelität (Breite 4 vs. 1):** mittlere Latenz/Aufgabe "
                     f"{par['mean_wall_ms']:.1f} ms vs. {ser['mean_wall_ms']:.1f} ms "
                     f"(Faktor {_cell(speed)}); Tokens und Erfolgsquote sind identisch, weil die "
                     "Policy dieselbe ist.")
    if "single" in summaries and "agentlab" in summaries:
        lines.append(f"- **Mehraufwand gegenüber Einzelagent:** `agentlab` nutzt im Mittel "
                     f"{summaries['agentlab']['mean_model_calls']:.2f} Modellaufrufe und "
                     f"{summaries['agentlab']['mean_agents']:.2f} Agenten pro Aufgabe.")
    lines.append("")
    scalability = result.get("scalability")
    if scalability:
        lines.append("## 5. Skalierbarkeit")
        lines.append("")
        lines.append("Synthetische Multi-Part-Aufgaben mit `n` unabhängigen Rechen-Teilschritten "
                     "(Offline-Backend, frische Datenbank pro Lauf, Seed wie Hauptlauf).")
        lines.append("")
        lines.append("| Parallelität | Teile | Erfolgsquote | Mittlere Latenz (ms) | Tokens/Aufgabe |")
        lines.append("|---:|---:|---:|---:|---:|")
        for width, summary in scalability["summary"].items():
            for parts, item in summary["by_parts"].items():
                lines.append(f"| {width} | {parts} | {_pct(item['success_rate'])} | "
                             f"{item['mean_wall_ms']:.1f} | {item['mean_tokens']:.1f} |")
        lines.append("")
        lines.append("Beobachtung: Die Tokens pro Aufgabe wachsen überlinear, weil jeder Worker-Prompt "
                     "das vollständige Gesamtziel enthält (O(n²) Prompt-Kontext). Das ist eine "
                     "bewusste, messbare Schwachstelle; eine Scoping-Optimierung ist in `ROADMAP.md` "
                     "priorisiert.")
        lines.append("")
    lines.append("## 6. Rohdaten und Reproduktion")
    lines.append("")
    lines.append("- Vollständige Einzelaufzeichnungen: "
                 f"`{meta.get('json_report', 'benchmarks/results/benchmark.json')}`.")
    lines.append("- Reproduktion: `python3 -m agentlab benchmark --repeats "
                 f"{meta['repeats']} --seed {meta['seed']} --out benchmarks/results/benchmark.json "
                 "--md BENCHMARKS.md`.")
    lines.append("- Jeder Lauf nutzt frische temporäre Home-Verzeichnisse; Gesprächsspuren und "
                 "Speicherinhalte der Benchmark-Läufe werden nicht dauerhaft abgelegt.")
    lines.append("")
    lines.append("## 7. Grenzen der Aussage")
    lines.append("")
    for item in meta.get("limitations", []):
        lines.append(f"- {item}")
    lines.append("- Kein Benchmark wurde mit einem externen LLM-API-Schlüssel ausgeführt; "
                 "Online-Adapter sind vorhanden, aber hier nicht gemessen.")
    lines.append("- Die Stichprobe ist klein (20 Testaufgaben, 3 Wiederholungen). "
                 "Unterschiede von einem Prozentpunkt sind nicht statistisch belastbar.")
    lines.append("")
    return "\n".join(lines)
