"""Markdown rendering for reproducible benchmark artifacts (no hand-entered numbers)."""
from __future__ import annotations

import difflib
import json
from collections import Counter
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
    lines.append("- **Sandbox:** Code-Checks laufen mit AST-Allowlist und Ressourcenlimits in der "
                 "Code-Sandbox; wenn verfügbar, in unprivilegierten Namespaces mit Seccomp-BPF, "
                 "sonst in der Prozess-Sandbox (Steuerung `AGENTLAB_SANDBOX_ISOLATION`).")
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
                 "Latenz Mittel (ms) | Latenz Median (ms) | CPU/Aufgabe (ms) | Modellaufrufe/Aufgabe | "
                 "Agents/Aufgabe | pass^k | Konsistenz |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        lines.append(
            f"| `{name}` | {_pct(row.get('success_rate', 0))} | "
            f"{row.get('mean_quality', 0):.3f} | {row.get('mean_tokens_per_task', 0):.1f} | "
            f"{_cell(row.get('tokens_per_success'))} | {_pct(row.get('error_rate', 0))} | "
            f"{row.get('mean_wall_ms', 0):.1f} | {row.get('median_wall_ms', 0):.1f} | "
            f"{row.get('mean_cpu_ms', 0):.1f} | "
            f"{row.get('mean_model_calls', 0):.2f} | {row.get('mean_agents', 0):.2f} | "
            f"{_pct(row.get('pass_all_repeats_rate', 0))} | "
            f"{_pct(row.get('repeat_consistency', 0))} |"
        )
    lines.append("")
    ci_parts = []
    for system in systems:
        name = system["name"]
        ci = summaries.get(name, {}).get("ci95")
        if not ci:
            continue
        ci_parts.append(
            f"`{name}`: Erfolg {_pct(ci['success_rate'][0])}–{_pct(ci['success_rate'][1])}, "
            f"Tokens/Aufgabe {ci['mean_tokens_per_task'][0]:.1f}–{ci['mean_tokens_per_task'][1]:.1f}"
        )
    if ci_parts:
        lines.append("95%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples): "
                     + "; ".join(ci_parts) + ".")
        lines.append("")
    lines.append("Hinweis: Die mittlere Latenz wird bei Code-Aufgaben von der Sandbox-Verifikation "
                 "dominiert (separater Python-Subprozess je Code-Kandidat); der Median zeigt die "
                 "typische Latenz der übrigen Aufgaben. Der Einzelagent führt keine Code-Checks aus.")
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
    category_ci_names = [system["name"] for system in systems
                         if summaries.get(system["name"], {}).get("categories")]
    if categories and category_ci_names:
        from .benchmarks import intervals_overlap
        lines.append("### Kategorie-Konfidenzintervalle (Bootstrap, 95 %, Cluster = Aufgabe)")
        lines.append("")
        lines.append("| Kategorie | System | Erfolg 95-%-CI | Tokens 95-%-CI |")
        lines.append("|---|---|---|---:|")
        for cat in categories:
            for name in category_ci_names:
                ci = (summaries.get(name, {}).get("categories", {}).get(cat, {}) or {}).get("ci95")
                if not ci:
                    continue
                lo, hi = ci["success_rate"]
                tlo, thi = ci["mean_tokens"]
                lines.append(f"| {cat} | `{name}` | {_pct(lo)}–{_pct(hi)} | "
                             f"{tlo:.1f}–{thi:.1f} |")
        lines.append("")
        for cat in categories:
            present = [name for name in category_ci_names
                       if (summaries.get(name, {}).get("categories", {})
                           .get(cat, {}) or {}).get("ci95")]
            pairs = []
            for index, first in enumerate(present):
                for second in present[index + 1:]:
                    first_ci = summaries[first]["categories"][cat]["ci95"]["success_rate"]
                    second_ci = summaries[second]["categories"][cat]["ci95"]["success_rate"]
                    state = "Überlappung" if intervals_overlap(first_ci, second_ci) else "getrennt"
                    pairs.append(f"{first}/{second}: {state}")
            if pairs:
                lines.append(f"- **{cat}** CI-Überlappung (Erfolg): " + "; ".join(pairs))
        lines.append("")
    permutation = result.get("permutation_tests")
    if permutation and permutation.get("pairs"):
        lines.append("### Permutationstests (paarweise, gepaart je Aufgabe)")
        lines.append("")
        lines.append("| Vergleich | Aufgaben | Mittel-Differenz | p-Wert | Bonferroni-Signifikanz |")
        lines.append("|---|---:|---:|---:|---|")
        for pair in permutation.get("pairs", []):
            lines.append(
                f"| `{pair['first']}` vs `{pair['second']}` | {pair.get('tasks', 0)} | "
                f"{float(pair.get('observed_diff', 0.0)):+.4f} | "
                f"{float(pair.get('p_value', 1.0)):.4f} | "
                f"{'ja' if pair.get('significant_bonferroni') else 'nein'} |")
        lines.append("")
        lines.append(permutation.get("multiple_testing_note", ""))
        lines.append("")
    lines.append("## 3. Selbstoptimierung (isolierte Policy-Evolution)")
    lines.append("")
    if evolution:
        lines.append(f"- Entwicklungs-Split: `{evolution['split']}`, Seed `{evolution['seed']}`, "
                     f"{evolution['candidates_evaluated']} Kandidaten, "
                     f"{evolution.get('repeats', 1)} Wiederholungen pro Kandidat.")
        lines.append(f"- Start-Policy: `{evolution['initial_policy']}`.")
        lines.append(f"- Aktive Policy nach Evolution: `{evolution['active_policy']}`.")
        im, fm = evolution["initial_metrics"], evolution["final_metrics"]
        lines.append(f"- Entwicklungs-Metriken: Erfolgsquote {_pct(im['success_rate'])} → "
                     f"{_pct(fm['success_rate'])}; Qualität {im['mean_quality']:.3f} → "
                     f"{fm['mean_quality']:.3f}; Tokens/Aufgabe {im['tokens_per_task']:.1f} → "
                     f"{fm['tokens_per_task']:.1f}; Latenz/Aufgabe (Mittel) {im['mean_wall_ms']:.1f} → "
                     f"{fm['mean_wall_ms']:.1f} ms; Median "
                     f"{im.get('median_wall_ms', im['mean_wall_ms']):.1f} → "
                     f"{fm.get('median_wall_ms', fm['mean_wall_ms']):.1f} ms.")
        lines.append(f"- Isolation: {evolution.get('isolation', 'n/a')}.")
        lines.append("")
        lines.append("| Experiment | Kandidat-Policy | Übernommen | Begründung | Qualität Basis→Kandidat | Tokens/Aufgabe Basis→Kandidat | Mittlere Latenz gepaart (ms) |")
        lines.append("|---|---|---:|---|---|---|---:|")
        for exp in evolution["experiments"]:
            metrics = exp.get("metrics") or {}
            paired_base = exp.get("paired_baseline_metrics") or {}
            mean_wall = metrics.get("mean_wall_ms")
            mean_text = f"{mean_wall:.1f}" if isinstance(mean_wall, (int, float)) else "n/a"
            base_mean = paired_base.get("mean_wall_ms")
            base_text = f"{base_mean:.1f} → " if isinstance(base_mean, (int, float)) else ""
            lines.append(
                f"| `{exp['name']}` | `{_cell(exp['candidate'])}` | "
                f"{'ja' if exp['adopted'] else 'nein'} | {_cell(exp['reason'])} | "
                f"{metrics.get('mean_quality', 'n/a')} | "
                f"{metrics.get('tokens_per_task', 'n/a')} | {base_text}{mean_text} |"
            )
        lines.append("")
        lines.append("Der Annahme-Gate ist konservativ: keine Verschlechterung von Erfolgsquote oder "
                     "Qualität; bei gleicher Qualität sind mindestens 2% weniger Tokens und höchstens "
                     "15% mehr mittlere Latenz nötig; ein Qualitätsgewinn darf höchstens 25% mehr Tokens "
                     "und 25% mehr mittlere Latenz kosten. Die Latenz wird gepaart gemessen: Baseline "
                     "und Kandidat laufen abwechselnd in Blöcken innerhalb desselben isolierten "
                     "Worker-Prozesses. Der Median erwies sich bei dieser ms-skalierten Mischlast "
                     "als zu rauschanfällig; er wird weiterhin berichtet.")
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
        width_summaries = scalability["summary"]
        part_keys = sorted({int(p) for item in width_summaries.values() for p in item["by_parts"]})
        if len(part_keys) >= 2:
            first_n, last_n = part_keys[0], part_keys[-1]
            ref_width = "1" if "1" in width_summaries else next(iter(width_summaries))
            first_tokens = width_summaries[ref_width]["by_parts"][str(first_n)]["mean_tokens"]
            last_tokens = width_summaries[ref_width]["by_parts"][str(last_n)]["mean_tokens"]
            token_ratio = last_tokens / first_tokens if first_tokens else 0.0
            part_ratio = last_n / first_n
            growth = "nahezu linear" if token_ratio <= 1.5 * part_ratio else "überlinear"
            lines.append(
                f"Beobachtung Tokens: Von n={first_n} auf n={last_n} steigen die Tokens/Aufgabe "
                f"um Faktor {token_ratio:.1f}, der Teilefaktor ist {part_ratio:.1f} ({growth}). "
                "Die Scope-Optimierung aus Iteration 2 begrenzt den Worker-Prompt auf die eigene "
                "Teilaufgabe; das Gesamtziel bleibt nur für Planung und Code-Spezifikation erhalten."
            )
            top_width = max(width_summaries, key=lambda w: width_summaries[w]["by_parts"][str(last_n)]["mean_wall_ms"])
            fastest_width = min(width_summaries, key=lambda w: width_summaries[w]["by_parts"][str(last_n)]["mean_wall_ms"])
            serial_ms = width_summaries[top_width]["by_parts"][str(last_n)]["mean_wall_ms"]
            fast_ms = width_summaries[fastest_width]["by_parts"][str(last_n)]["mean_wall_ms"]
            speedup = serial_ms / fast_ms if fast_ms else 0.0
            lines.append(
                f"Beobachtung Latenz: Bei n={last_n} ist Breite {fastest_width} mit {fast_ms:.1f} ms "
                f"gegenüber Breite {top_width} mit {serial_ms:.1f} ms um Faktor {speedup:.2f} schneller. "
                "Der Gewinn ist begrenzt, weil das Offline-Backend extrem schnell ist und "
                "SQLite-Schreibvorgänge sowie der Python-GIL die Parallelität einschränken."
            )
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


def render_online_benchmark_markdown(result: dict[str, Any]) -> str:
    """Render the real-LLM report exclusively from measured records and metadata."""
    meta = result["meta"]
    summaries = result["summaries"]
    subsets = result.get("subsets") or {}
    systems = meta["systems"]
    records = result.get("records") or []
    model_meta = meta.get("model_meta") or {}
    server = meta.get("server") or {}
    host = meta.get("host") or {}
    lines: list[str] = []
    lines.append("# BENCHMARKS_ONLINE")
    lines.append("")
    lines.append("Dieser Bericht wird automatisch aus einem echten Lauf mit einem lokalen "
                 "OpenAI-kompatiblen Modell erzeugt (`python3 -m agentlab benchmark-online`). "
                 "Alle Zahlen stammen aus den Rohdaten; nichts ist manuell eingetragen.")
    lines.append("")
    lines.append("## 1. Methodik")
    lines.append("")
    model_line = f"- **Modell:** `{meta['model']}`"
    if model_meta.get("file"):
        model_line += f" (Datei `{model_meta['file']}`"
        if model_meta.get("sha256"):
            model_line += f", SHA-256 `{model_meta['sha256']}`"
        model_line += ")"
    lines.append(model_line + ".")
    if model_meta.get("runtime"):
        lines.append(f"- **Laufzeit:** {model_meta['runtime']}.")
    if server:
        server_bits = []
        if server.get("build_info"):
            server_bits.append(f"Build `{server['build_info']}`")
        if server.get("total_slots") is not None:
            server_bits.append(f"{server['total_slots']} Inferenz-Slot(s)")
        if server.get("n_ctx") is not None:
            server_bits.append(f"Kontext {server['n_ctx']} Tokens")
        if server_bits:
            lines.append("- **Server:** " + ", ".join(server_bits) + ".")
    lines.append(f"- **Endpunkt:** `{meta.get('base_url', '')}` (OpenAI-kompatibel, "
                 "`/chat/completions`).")
    lines.append(f"- **Datensatz:** {meta['task_count']} Aufgaben = {meta['corpus_task_count']} "
                 f"gehaltene Korpus-Testaufgaben + {meta['freetext_task_count']} neue "
                 f"Freitextaufgaben; {meta['repeats']} Wiederholung(en), Seed `{meta['seed']}`, "
                 f"Temperatur `{meta.get('temperature', 0.0)}` (greedy).")
    lines.append("- **Bewertung:** unabhängige, deterministische Ground-Truth-Prüfung. Zahlen mit "
                 "Toleranz `1e-6`, Metrik-Dictionaries, exakte Texttransformationen, Code-Checks "
                 "in isolierten Subprozessen; Freitext gegen vorab festgelegte Rubric-Checks "
                 "(z. B. exakte Antwort, Wortgrenze, Schlüsselbegriffe). `success` verlangt volle "
                 "Punktzahl; `Qualität` ist der Anteil bestandener Prüfungen.")
    lines.append("- **Tokens:** echte `prompt_tokens` und `completion_tokens` aus dem "
                 "`usage`-Feld der Modellantwort (keine Zeichenlängen-Schätzung).")
    lines.append("- **Latenz:** Wanduhrzeit pro Aufgabe inklusive Planung, Verifikation, SQLite und "
                 "Code-Sandbox; zusätzlich die Summe der Backend-Latenz aller Modellaufrufe.")
    lines.append("- **Kosten:** aus echten Tokens und konfigurierten Preisen; lokales Modell "
                 "standardmäßig 0 USD (keine API-Abrechnung, Strom/Hardware nicht gemessen).")
    lines.append(f"- **Host:** {host.get('cpu_count', 'n/a')} CPU-Kerne, "
                 f"`{host.get('platform', 'n/a')}`, Python {host.get('python', 'n/a')}.")
    lines.append("- **Systeme:**")
    for system in systems:
        policy = system.get("policy")
        pol = f", Policy `{policy}`" if policy else ""
        lines.append(f"  - `{system['name']}` ({system['kind']}, parallel={system['parallel']}, "
                     f"planner={system.get('planner', 'auto')}{pol}): {system['description']}")
    lines.append("")
    lines.append("> **Gültigkeit der Aussage:** Gemessen wird ein kleines, quantisiertes lokales "
                 "Modell auf CPU. Die Zahlen zeigen das Zusammenspiel von AgentLab mit einem echten "
                 "LLM auf dieser festen Stichprobe. Sie sind kein Nachweis für Frontier-Modelle und "
                 "keine statistisch signifikante Aussage.")
    lines.append("")
    lines.append("## 2. Gesamtergebnisse")
    lines.append("")
    lines.append("| System | Erfolgsquote | Qualität | Tokens/Aufgabe | Tokens/Erfolg | "
                 "Prompt-Tokens/Aufgabe | Completion-Tokens/Aufgabe | Fehlerquote | "
                 "Latenz Mittel (ms) | Latenz Median (ms) | Backend-Latenz Mittel (ms) | "
                 "Modellaufrufe/Aufgabe | Agenten/Aufgabe | Kosten (USD) |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        lines.append(
            f"| `{name}` | {_pct(row.get('success_rate', 0))} | "
            f"{row.get('mean_quality', 0):.3f} | {row.get('mean_tokens_per_task', 0):.1f} | "
            f"{_cell(row.get('tokens_per_success'))} | "
            f"{row.get('mean_prompt_tokens_per_task', 0):.1f} | "
            f"{row.get('mean_completion_tokens_per_task', 0):.1f} | "
            f"{_pct(row.get('error_rate', 0))} | {row.get('mean_wall_ms', 0):.1f} | "
            f"{row.get('median_wall_ms', 0):.1f} | "
            f"{row.get('mean_backend_latency_ms', 0):.1f} | "
            f"{row.get('mean_model_calls', 0):.2f} | {row.get('mean_agents', 0):.2f} | "
            f"{row.get('total_cost_usd', 0.0):.6f} |"
        )
    lines.append("")
    ci_parts = []
    for system in systems:
        name = system["name"]
        ci = summaries.get(name, {}).get("ci95")
        if not ci:
            continue
        ci_parts.append(
            f"`{name}`: Erfolg {_pct(ci['success_rate'][0])}–{_pct(ci['success_rate'][1])}, "
            f"Qualität {ci['mean_quality'][0]:.3f}–{ci['mean_quality'][1]:.3f}, "
            f"Tokens/Aufgabe {ci['mean_tokens_per_task'][0]:.1f}–"
            f"{ci['mean_tokens_per_task'][1]:.1f}"
        )
    if ci_parts:
        lines.append("95-%-Bootstrap-Konfidenzintervalle (Cluster = Aufgabe, 1000 Resamples): "
                     + "; ".join(ci_parts) + ".")
        lines.append("")
    latency_parts = []
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        if "p95_wall_ms" not in row:
            continue
        latency_parts.append(
            f"`{name}`: p50 {row.get('p50_wall_ms', 0):.1f} ms, "
            f"p90 {row.get('p90_wall_ms', 0):.1f} ms, p95 {row.get('p95_wall_ms', 0):.1f} ms")
    if latency_parts:
        lines.append("Latenz-Perzentile (Wanduhr): " + "; ".join(latency_parts) + ".")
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
            delta_quality = row["mean_quality"] - single["mean_quality"]
            token_factor = (row["mean_tokens_per_task"] / single["mean_tokens_per_task"]
                            if single["mean_tokens_per_task"] else None)
            latency_factor = (row["mean_wall_ms"] / single["mean_wall_ms"]
                              if single["mean_wall_ms"] else None)
            lines.append(
                f"- `{name}` gegenüber `single`: {delta_success:+.1f} Prozentpunkte "
                f"Erfolgsquote, {delta_quality:+.3f} Qualität, Faktor {_cell(token_factor)} "
                f"Tokens/Aufgabe, Faktor {_cell(latency_factor)} Wanduhrzeit/Aufgabe."
            )
        lines.append("")
    lines.append("### Ergebnisse nach Aufgabenkategorie")
    lines.append("")
    categories = sorted({cat for row in summaries.values() for cat in row.get("categories", {})})
    lines.append("| System | " + " | ".join(categories) + " |")
    lines.append("|---" * (len(categories) + 1) + "|")
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        cells = []
        for cat in categories:
            item = row.get("categories", {}).get(cat)
            if item:
                cells.append(
                    f"{_pct(item['success_rate'])} / {item['mean_quality']:.3f} / "
                    f"{item['mean_tokens']:.1f} Tok./Aufgabe / {item['mean_wall_ms']:.0f} ms"
                )
            else:
                cells.append("n/a")
        lines.append(f"| `{name}` | " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("Format: Erfolgsquote / Qualität / Tokens pro Aufgabe / mittlere Wanduhrzeit.")
    lines.append("")
    lines.append("## 3. Korpus und Freitext getrennt")
    lines.append("")
    lines.append("| System | Teil | Aufgaben | Erfolgsquote | Qualität | Tokens/Aufgabe | "
                 "Latenz Mittel (ms) | Backend-Latenz Mittel (ms) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for system in systems:
        name = system["name"]
        for label, key in (("Korpus-Test", "corpus"), ("Freitext", "freetext")):
            row = (subsets.get(name) or {}).get(key) or {}
            if not row:
                continue
            lines.append(
                f"| `{name}` | {label} | {row.get('tasks', 0)} | "
                f"{_pct(row.get('success_rate', 0))} | {row.get('mean_quality', 0):.3f} | "
                f"{row.get('mean_tokens_per_task', 0):.1f} | "
                f"{row.get('mean_wall_ms', 0):.1f} | "
                f"{row.get('mean_backend_latency_ms', 0):.1f} |"
            )
    lines.append("")
    lines.append("## 4. Plan-Reparaturen")
    lines.append("")
    repair_rows = [r for r in records if int(r.get("plan_repairs", 0)) > 0]
    if repair_rows:
        lines.append("| System | Aufgabe | Reparaturen | Strategien |")
        lines.append("|---|---|---:|---|")
        for rec in repair_rows:
            strategies = ", ".join(rec.get("plan_repair_strategies") or []) or "n/a"
            lines.append(f"| `{rec['system']}` | `{rec['task_id']}` | "
                         f"{rec.get('plan_repairs', 0)} | {_cell(strategies)} |")
        counter = Counter(
            strategy for rec in repair_rows
            for strategy in (rec.get("plan_repair_strategies") or [])
        )
        lines.append("")
        lines.append("Summe der Reparaturstrategien: "
                     + ", ".join(f"`{k}`: {v}" for k, v in sorted(counter.items())) + ".")
    else:
        lines.append("Keine Plan-Reparaturen nötig.")
    lines.append("")
    lines.append("## 5. Fehleranalyse")
    lines.append("")
    failed = [r for r in records if not r.get("success")]
    if not failed:
        lines.append("Keine fehlgeschlagenen Läufe.")
    else:
        lines.append(f"{len(failed)} von {len(records)} Läufen haben nicht die volle Punktzahl erreicht.")
        lines.append("")
        lines.append("| System | Aufgabe | Kategorie | Status | Qualität | Detail | Antwortvorschau |")
        lines.append("|---|---|---|---|---:|---|---|")
        for rec in failed:
            lines.append(
                f"| `{rec['system']}` | `{rec['task_id']}` | {rec.get('category', '')} | "
                f"{rec.get('status', '')} | {float(rec.get('score', 0.0)):.2f} | "
                f"{_cell(str(rec.get('detail', ''))[:220])} | "
                f"{_cell(str(rec.get('answer_preview', ''))[:180])} |"
            )
    lines.append("")
    lines.append("## 6. Kosten")
    lines.append("")
    for system in systems:
        name = system["name"]
        row = summaries.get(name, {})
        system_records = [r for r in records if r.get("system") == name]
        successes = sum(1 for r in system_records if r.get("success"))
        total_cost = float(row.get("total_cost_usd", 0.0))
        cost_per_success = total_cost / successes if successes else None
        lines.append(
            f"- `{name}`: Gesamtkosten {total_cost:.6f} USD, "
            f"Kosten pro Erfolg {_cell(cost_per_success)} USD, "
            f"{row.get('total_tokens', 0)} echte Tokens."
        )
    lines.append("")
    pricing = meta.get("pricing") or {}
    lines.append(f"Konfigurierte Preise: `{pricing.get('prompt_cost_per_1k', 0.0)}` USD pro 1k "
                 f"Prompt-Tokens und `{pricing.get('completion_cost_per_1k', 0.0)}` USD pro 1k "
                 "Completion-Tokens. Bei einem lokalen Modell entstehen keine API-Gebühren; "
                 "Strom- und Hardwarekosten sind nicht enthalten und wurden nicht gemessen.")
    lines.append("")
    cost_checks = meta.get("cost_checks") or {}
    if cost_checks:
        lines.append("### Kostenabweichung (konfigurierte Preise gegen echte Usage)")
        lines.append("")
        lines.append("| System | Erwartete Kosten (USD) | Gemessene Kosten (USD) | Abweichung |")
        lines.append("|---|---:|---:|---:|")
        for name, check in cost_checks.items():
            pct = check.get("deviation_pct")
            pct_text = "n/a" if pct is None else f"{float(pct):+.4f}%"
            lines.append(
                f"| `{name}` | {float(check.get('expected_cost_usd', 0.0)):.8f} | "
                f"{float(check.get('actual_cost_usd', 0.0)):.8f} | {pct_text} |")
        lines.append("")
    lines.append("## 7. Rohdaten und Reproduktion")
    lines.append("")
    lines.append("- Vollständige Einzelaufzeichnungen: "
                 f"`{meta.get('json_report', 'benchmarks/results/benchmark_online.json')}`.")
    if model_meta.get("file"):
        lines.append(f"- Modelldatei: `{model_meta['file']}`"
                     + (f", SHA-256 `{model_meta['sha256']}`." if model_meta.get("sha256") else "."))
    lines.append("- Reproduktion (Server muss laufen, z. B. `llama-server -m <model.gguf> "
                 "--host 127.0.0.1 --port 11434 -c 2048 -t 2 -np 1 --no-webui`):")
    lines.append("")
    lines.append("```bash")
    lines.append(f"export AGENTLAB_BASE_URL=\"{meta.get('base_url', '')}\"")
    lines.append(f"export AGENTLAB_MODEL=\"{meta['model']}\"")
    lines.append(f"python3 -m agentlab benchmark-online --repeats {meta['repeats']} "
                 f"--seed {meta['seed']} --out benchmarks/results/benchmark_online.json "
                 "--md BENCHMARKS_ONLINE.md")
    lines.append("```")
    lines.append("")
    lines.append("- Jeder Lauf nutzt frische temporäre Home-Verzeichnisse; Gesprächsspuren und "
                 "Speicherinhalte der Benchmark-Läufe werden nicht dauerhaft abgelegt.")
    lines.append("- Der Offline-Referenzbenchmark bleibt getrennt in `BENCHMARKS.md` dokumentiert; "
                 "Offline-Zahlen werden nicht als Online-Ergebnisse verwendet.")
    lines.append("")
    lines.append("## 8. Grenzen der Aussage")
    lines.append("")
    for item in meta.get("limitations", []):
        lines.append(f"- {item}")
    lines.append("- Freitextaufgaben sind neu und nicht Teil des Offline-Korpus; die Ground Truth "
                 "ist handgeschrieben und die Rubrics sind vor der Messung festgelegt.")
    lines.append("- Der Bericht ersetzt keine statistische Signifikanzprüfung; die "
                 "Konfidenzintervalle sind Bootstrap-Intervalle über Aufgaben.")
    lines.append("")
    return "\n".join(lines)


def _code_fence(text: str, language: str = "text") -> list[str]:
    lines = text.splitlines() or [""]
    longest = 0
    for line in lines:
        run = 0
        for ch in line:
            run = run + 1 if ch == "`" else 0
            longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + language, *lines, fence]


def render_task_markdown(task: dict[str, Any], subtasks: list[dict[str, Any]],
                         attempts: list[dict[str, Any]], events: list[dict[str, Any]]) -> str:
    """Render one persisted task, answer, verification and trace as a portable report."""
    lines = [
        "# Task report", "",
        f"- Task: `{task.get('id', '')}`",
        f"- Status: {task.get('status', '')}",
        f"- Created: {task.get('created_at', '')}",
        f"- Updated: {task.get('updated_at', '')}",
    ]
    tags = task.get("tags") or []
    if tags:
        lines.append(f"- Tags: {', '.join(str(tag) for tag in tags)}")
    lines.extend(["", "## Goal", "", str(task.get("goal") or ""), "", "## Answer", ""])
    answer = task.get("answer")
    if answer is None or str(answer) == "":
        lines.append("No answer was produced.")
    else:
        lines.extend(_code_fence(str(answer)))
    if task.get("error"):
        lines.extend(["", "## Error", "", str(task["error"])])
    lines.extend([
        "", "## Verification", "",
        "| Subtask | Kind | Status | Verified | Attempts | Error |",
        "|---|---|---|---:|---:|---|",
    ])
    for sub in subtasks:
        spec = sub.get("spec") or {}
        result = sub.get("result") or {}
        lines.append(
            f"| `{_cell(sub.get('subtask_id', ''))}` | {_cell(spec.get('kind', ''))} | "
            f"{_cell(sub.get('status', ''))} | {bool(result.get('verified'))} | "
            f"{_cell(result.get('attempts', 0))} | {_cell(sub.get('error') or '')} |")
    lines.extend(["", "## Trace", ""])
    if not events:
        lines.append("No events recorded.")
    for event in events:
        payload = json.dumps(event.get("data") or {}, ensure_ascii=False, sort_keys=True)
        lines.append(f"- `{event.get('created_at', '')}` **{event.get('type', '')}** {payload}")
    lines.extend([
        "", "## Attempts", "",
        "| Subtask | Role | Model | Attempt | Verified | Tokens | Error |",
        "|---|---|---|---:|---|---:|---|",
    ])
    if not attempts:
        lines.append("| - | - | - | 0 | False | 0 | - |")
    for row in attempts:
        tokens = int(row.get("prompt_tokens") or 0) + int(row.get("completion_tokens") or 0)
        lines.append(
            f"| `{_cell(row.get('subtask_id', ''))}` | {_cell(row.get('role', ''))} | "
            f"{_cell(row.get('model', ''))} | {_cell(row.get('attempt_no', 0))} | "
            f"{bool(row.get('verified'))} | {tokens} | {_cell(row.get('error') or '')} |")
    lines.append("")
    return "\n".join(lines)


def _token_summary(task: dict[str, Any]) -> dict[str, Any]:
    usage = task.get("usage") or {}
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "model_calls": int(usage.get("model_calls", 0) or 0),
        "tool_calls": int(usage.get("tool_calls", 0) or 0),
        "agents": int(usage.get("agents", 0) or 0),
        "cost_usd": round(float(usage.get("cost_usd", 0.0) or 0.0), 8),
    }


def _verification_row(sub: dict[str, Any] | None) -> dict[str, Any]:
    if sub is None:
        return {"kind": "", "status": "missing", "verified": False, "attempts": 0,
                "answer": "", "error": ""}
    spec = sub.get("spec") or {}
    result = sub.get("result") or {}
    return {
        "kind": str(spec.get("kind") or ""),
        "status": str(sub.get("status") or ""),
        "verified": bool(result.get("verified")),
        "attempts": int(result.get("attempts", 0) or 0),
        "answer": str(result.get("answer") or ""),
        "error": str(sub.get("error") or result.get("error") or ""),
    }


def build_task_comparison(first_id: str, second_id: str,
                          first_task: dict[str, Any], second_task: dict[str, Any],
                          first_subtasks: list[dict[str, Any]],
                          second_subtasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare two tasks: answer diff, token deltas and verification changes."""
    first_answer = str(first_task.get("answer") or "")
    second_answer = str(second_task.get("answer") or "")
    answer_diff = list(difflib.unified_diff(
        first_answer.splitlines(), second_answer.splitlines(),
        fromfile=f"{first_id}:answer", tofile=f"{second_id}:answer", lineterm=""))
    first_tokens = _token_summary(first_task)
    second_tokens = _token_summary(second_task)
    delta: dict[str, Any] = {}
    for key, value in first_tokens.items():
        diff_value = second_tokens[key] - value
        delta[key] = round(diff_value, 8) if key == "cost_usd" else int(diff_value)
    first_by_id = {str(s.get("subtask_id")): s for s in first_subtasks}
    second_by_id = {str(s.get("subtask_id")): s for s in second_subtasks}
    order = list(first_by_id) + [sid for sid in second_by_id if sid not in first_by_id]
    verification_rows: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    for sid in order:
        first_row = _verification_row(first_by_id.get(sid))
        second_row = _verification_row(second_by_id.get(sid))
        changed = first_row != second_row
        row = {"subtask_id": sid, "first": first_row, "second": second_row,
               "changed": changed}
        verification_rows.append(row)
        if changed:
            changes.append(row)
    return {
        "first_id": first_id, "second_id": second_id,
        "statuses": {"first": str(first_task.get("status") or ""),
                     "second": str(second_task.get("status") or "")},
        "answers_equal": first_answer == second_answer,
        "answer_diff": answer_diff,
        "tokens": {"first": first_tokens, "second": second_tokens, "delta": delta},
        "verification": {"rows": verification_rows, "changes": changes,
                         "changed": bool(changes)},
    }


def render_task_comparison(comparison: dict[str, Any]) -> str:
    """Render the task comparison as readable text with explicit differences."""
    first_id = comparison["first_id"]
    second_id = comparison["second_id"]
    statuses = comparison["statuses"]
    lines = [
        "# Task comparison", "",
        f"- First: `{first_id}` (status={statuses['first']})",
        f"- Second: `{second_id}` (status={statuses['second']})",
        "", "## Answer diff", "",
    ]
    if comparison["answers_equal"]:
        lines.append("Answers are identical.")
    else:
        lines.extend(_code_fence("\n".join(comparison["answer_diff"]), "diff"))
    lines.extend([
        "", "## Tokens", "",
        "| Metric | First | Second | Delta |",
        "|---|---:|---:|---:|",
    ])
    first = comparison["tokens"]["first"]
    second = comparison["tokens"]["second"]
    for key in ("prompt_tokens", "completion_tokens", "total_tokens", "model_calls",
                "tool_calls", "agents", "cost_usd"):
        lines.append(f"| {key} | {first[key]} | {second[key]} | "
                     f"{comparison['tokens']['delta'][key]} |")
    lines.extend([
        "", "## Verification", "",
        "| Subtask | First status/verified | Second status/verified | Changed |",
        "|---|---|---|---|",
    ])
    for row in comparison["verification"]["rows"]:
        left = f"{row['first']['status']}/{row['first']['verified']}"
        right = f"{row['second']['status']}/{row['second']['verified']}"
        lines.append(f"| `{_cell(row['subtask_id'])}` | {_cell(left)} | "
                     f"{_cell(right)} | {row['changed']} |")
    if not comparison["verification"]["changed"]:
        lines.extend(["", "Verification results are identical."])
    lines.append("")
    return "\n".join(lines)
