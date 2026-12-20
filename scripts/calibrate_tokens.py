"""Fit a token-estimation factor from real usage samples in a benchmark JSON file.

Reads explicit ``samples`` entries or enriched online records that contain
``prompt_chars``/``completion_chars`` next to real ``prompt_tokens``/``completion_tokens``.
If the input has no character counts, it reports ``insufficient_data`` instead of inventing
a factor. Writes ``benchmarks/results/token_calibration.json`` by default.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentlab.calibration import (  # noqa: E402
    DEFAULT_CHARS_PER_TOKEN, fit_chars_per_token, samples_from_online_data,
)


def calibrate(path: str | Path) -> dict:
    source = Path(path)
    if not source.exists():
        return {"status": "missing_input", "input": str(source), "samples": 0,
                "default_chars_per_token": DEFAULT_CHARS_PER_TOKEN}
    data = json.loads(source.read_text(encoding="utf-8"))
    samples = samples_from_online_data(data if isinstance(data, dict) else {})
    fitted = fit_chars_per_token(samples)
    if not fitted.get("ok"):
        return {
            "status": "insufficient_data",
            "input": str(source),
            "reason": "input has no records with character counts paired to real tokens",
            "samples": 0,
            "default_chars_per_token": DEFAULT_CHARS_PER_TOKEN,
        }
    return {"status": "ok", "input": str(source), **fitted}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    path = Path(args[0]) if args else Path("benchmarks/results/benchmark_online.json")
    out = Path(args[1]) if len(args) > 1 else Path("benchmarks/results/token_calibration.json")
    result = calibrate(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
