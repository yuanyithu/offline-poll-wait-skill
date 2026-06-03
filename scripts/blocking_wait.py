#!/usr/bin/env python3
"""Foreground blocking wait wrapper for long experiments.

Runs a read-only status command on an interval, appends JSONL logs, and exits
on success, failure, checker-error limit, ambiguity, or max wait timeout.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def as_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def tail(text: str, limit: int) -> str:
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    return text[-limit:]


def compile_regex(pattern: str | None, name: str) -> re.Pattern[str] | None:
    if not pattern:
        return None
    try:
        return re.compile(pattern, re.MULTILINE)
    except re.error as exc:
        raise SystemExit(f"invalid {name}: {exc}") from exc


def write_jsonl(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
        fh.flush()


def run_check(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    try:
        proc = subprocess.run(
            args.check_cmd,
            shell=True,
            cwd=args.cwd,
            text=True,
            capture_output=True,
            timeout=args.check_timeout_seconds,
        )
        elapsed = time.monotonic() - started
        return {
            "checker_error": None,
            "returncode": proc.returncode,
            "stdout": proc.stdout or "",
            "stderr": proc.stderr or "",
            "check_elapsed_seconds": round(elapsed, 3),
        }
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - started
        return {
            "checker_error": f"check command timed out after {args.check_timeout_seconds}s",
            "returncode": None,
            "stdout": as_text(exc.stdout),
            "stderr": as_text(exc.stderr),
            "check_elapsed_seconds": round(elapsed, 3),
        }
    except Exception as exc:  # noqa: BLE001 - checker failures must be logged, not hidden.
        elapsed = time.monotonic() - started
        return {
            "checker_error": f"{type(exc).__name__}: {exc}",
            "returncode": None,
            "stdout": "",
            "stderr": "",
            "check_elapsed_seconds": round(elapsed, 3),
        }


def classify(args: argparse.Namespace, check: dict[str, Any]) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if check["checker_error"]:
        return "check_error", [check["checker_error"]]

    combined = f"{check['stdout']}\n{check['stderr']}"
    success = False
    failure = False

    if args.success_exit_code is not None and check["returncode"] in args.success_exit_code:
        success = True
        reasons.append(f"success_exit_code={check['returncode']}")
    if args.failure_exit_code is not None and check["returncode"] in args.failure_exit_code:
        failure = True
        reasons.append(f"failure_exit_code={check['returncode']}")
    if args.success_regex and args.success_regex.search(combined):
        success = True
        reasons.append("success_regex")
    if args.failure_regex and args.failure_regex.search(combined):
        failure = True
        reasons.append("failure_regex")

    if success and failure:
        return "ambiguous", reasons
    if failure:
        return "failure", reasons
    if success:
        return "success_candidate", reasons
    return "waiting", reasons or ["no stop criterion matched"]


def log_entry(
    args: argparse.Namespace,
    attempt: int,
    start_time: float,
    result: str,
    reasons: list[str],
    check: dict[str, Any] | None = None,
    success_count: int = 0,
) -> None:
    entry: dict[str, Any] = {
        "timestamp": utc_now(),
        "label": args.label,
        "attempt": attempt,
        "elapsed_seconds": round(time.monotonic() - start_time, 3),
        "result": result,
        "reasons": reasons,
        "success_count": success_count,
    }
    if check is not None:
        entry.update(
            {
                "returncode": check["returncode"],
                "check_elapsed_seconds": check["check_elapsed_seconds"],
                "checker_error": check["checker_error"],
                "stdout_tail": tail(check["stdout"], args.capture_chars),
                "stderr_tail": tail(check["stderr"], args.capture_chars),
            }
        )
    write_jsonl(Path(args.log_jsonl), entry)
    print(f"{entry['timestamp']} {result} reasons={','.join(reasons)}", flush=True)


def positive_int(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Block in the foreground while polling an experiment status command.")
    parser.add_argument("--label", default="experiment", help="Name written into each log entry.")
    parser.add_argument("--check-cmd", required=True, help="Read-only command that reports current experiment status.")
    parser.add_argument("--cwd", default=None, help="Working directory for the check command.")
    parser.add_argument("--success-regex", default=None, help="Regex that marks success when matched in stdout/stderr.")
    parser.add_argument("--failure-regex", default=None, help="Regex that marks failure when matched in stdout/stderr.")
    parser.add_argument("--success-exit-code", type=int, action="append", help="Exit code that marks success; repeatable.")
    parser.add_argument("--failure-exit-code", type=int, action="append", help="Exit code that marks failure; repeatable.")
    parser.add_argument("--min-success-count", type=positive_int, default=1, help="Require N consecutive success candidates.")
    parser.add_argument("--interval-seconds", type=positive_int, default=300, help="Seconds between checks.")
    parser.add_argument("--max-wait-seconds", type=positive_int, required=True, help="Maximum total wait time.")
    parser.add_argument("--check-timeout-seconds", type=positive_int, default=60, help="Maximum time for one check command.")
    parser.add_argument("--max-consecutive-check-errors", type=positive_int, default=3, help="Stop after N checker errors.")
    parser.add_argument("--capture-chars", type=int, default=2000, help="Tail chars of stdout/stderr to keep in logs.")
    parser.add_argument("--log-jsonl", required=True, help="Append-only JSONL log path.")
    parser.add_argument("--once", action="store_true", help="Run one check, log it, and exit without sleeping.")
    args = parser.parse_args()

    args.success_regex = compile_regex(args.success_regex, "success-regex")
    args.failure_regex = compile_regex(args.failure_regex, "failure-regex")
    if not (args.success_regex or args.success_exit_code is not None):
        raise SystemExit("provide at least one success criterion: --success-regex or --success-exit-code")
    if args.capture_chars < 0:
        raise SystemExit("--capture-chars must be >= 0")
    return args


def main() -> int:
    args = parse_args()
    start_time = time.monotonic()
    deadline = start_time + args.max_wait_seconds
    attempt = 0
    consecutive_errors = 0
    success_count = 0

    while True:
        attempt += 1
        check = run_check(args)
        result, reasons = classify(args, check)

        if result == "check_error":
            consecutive_errors += 1
            success_count = 0
            log_entry(args, attempt, start_time, result, reasons, check, success_count)
            if consecutive_errors >= args.max_consecutive_check_errors:
                log_entry(args, attempt, start_time, "checker_error_limit", ["too many consecutive checker errors"], None, success_count)
                return 3
        else:
            consecutive_errors = 0
            if result == "ambiguous":
                log_entry(args, attempt, start_time, result, reasons, check, success_count)
                return 4
            if result == "failure":
                log_entry(args, attempt, start_time, result, reasons, check, success_count)
                return 2
            if result == "success_candidate":
                success_count += 1
                final_result = "success" if success_count >= args.min_success_count else "success_candidate"
                log_entry(args, attempt, start_time, final_result, reasons, check, success_count)
                if final_result == "success":
                    return 0
            else:
                success_count = 0
                log_entry(args, attempt, start_time, result, reasons, check, success_count)

        if args.once:
            if result in {"success_candidate", "success"} and success_count >= args.min_success_count:
                return 0
            if result == "failure":
                return 2
            if result == "check_error":
                return 3
            if result == "ambiguous":
                return 4
            return 1

        now = time.monotonic()
        if now >= deadline:
            log_entry(args, attempt, start_time, "timeout", ["max wait expired"], None, success_count)
            return 124
        time.sleep(min(args.interval_seconds, max(0.0, deadline - now)))


if __name__ == "__main__":
    sys.exit(main())
