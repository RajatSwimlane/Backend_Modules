"""
Minimal Python sandbox for running candidate code against hidden test cases (T10).

Candidate contract:
    Define a function `solve(stdin: str) -> str` in your code.
    We read the test-case input, call solve(input), and compare the
    returned string (trimmed) to expected_output (trimmed).

Safety notes (read before shipping to prod):
    * subprocess + timeout is a convenience boundary, not a security boundary.
    * For production, run each test in a Docker container, firejail, nsjail,
      or an external judge like Judge0. Keep the same function contract.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List

_HARNESS = """# auto-generated harness
import sys

{user_code}

if __name__ == "__main__":
    input_data = sys.stdin.read()
    try:
        result = solve(input_data)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write("RUNTIME_ERROR:" + repr(exc))
        sys.exit(2)
    sys.stdout.write(str(result))
"""


def _run_one(code: str, input_str: str, expected: str, time_limit_ms: int) -> Dict:
    harness = _HARNESS.format(user_code=code)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as fh:
        fh.write(harness)
        path = Path(fh.name)

    try:
        proc = subprocess.run(
            [sys.executable, str(path)],
            input=input_str or "",
            capture_output=True,
            text=True,
            timeout=max(0.1, time_limit_ms / 1000),
        )
    except subprocess.TimeoutExpired:
        return {"passed": False, "error": "time limit exceeded"}
    except Exception as exc:  # noqa: BLE001
        return {"passed": False, "error": f"runner error: {exc}"}
    finally:
        try:
            path.unlink(missing_ok=True)
        except Exception:  # noqa: BLE001
            pass

    if proc.returncode != 0:
        return {"passed": False, "error": (proc.stderr or "nonzero exit").strip()[:500]}

    actual = (proc.stdout or "").strip()
    expected_clean = str(expected or "").strip()
    return {"passed": actual == expected_clean, "error": None}


def run_all_test_cases(
    *, code: str, test_cases: List[dict], time_limit_ms: int = 2000, max_score: float = 1.0
) -> Dict:
    if not code or not code.strip():
        return {
            "score": 0.0,
            "max_score": max_score,
            "passed_count": 0,
            "total_count": len(test_cases or []),
            "results": [],
            "note": "no code submitted",
        }

    results = []
    raw_earned = 0.0
    raw_total = 0.0

    for tc in test_cases or []:
        weight = float(tc.get("weight", 1))
        raw_total += weight
        r = _run_one(
            code=code,
            input_str=tc.get("input", ""),
            expected=tc.get("expected_output", ""),
            time_limit_ms=int(tc.get("time_limit_ms") or time_limit_ms),
        )
        if r["passed"]:
            raw_earned += weight
        results.append({"hidden": bool(tc.get("hidden", True)), **r})

    ratio = (raw_earned / raw_total) if raw_total > 0 else 0.0
    score = round(ratio * max_score, 2)
    return {
        "score": score,
        "max_score": max_score,
        "passed_count": sum(1 for r in results if r["passed"]),
        "total_count": len(results),
        "results": results,
    }
