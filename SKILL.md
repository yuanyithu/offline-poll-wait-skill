---
name: offline-poll-wait
description: "Safely pause Codex during /goal or other long-running scientific/server experiments by using a foreground blocking tool call that runs an offline local polling checker with JSONL logging, a carefully designed stop condition, and a bounded timeout. Use when Codex has deployed a long experiment, expects a long wait, has no useful intermediate work to do, wants to avoid repeated /goal activations or token waste, or must wait for a file/job/status condition before continuing. Do not use for short interactive tasks or when the stop criterion is unclear."
---

# Offline Poll Wait

## Purpose

Use this skill to make Codex wait cheaply and safely while a long experiment runs. The model does not keep thinking during the wait; a foreground tool call runs a small local checker that sleeps, polls, logs, and exits only on a trusted stop condition or a planned timeout.

This skill is especially for `/goal` workflows where repeated activations would waste tokens by inspecting half-finished experiment outputs.

## Core Rule

Do not start a blocking wait until you have designed and sanity-checked the offline checker. A wrong checker can stall the workflow, stop too early, or trigger expensive/incorrect downstream processing.

## When To Use

Use this skill when all are true:

- A long-running experiment, training job, server deployment, batch job, or remote command has been started.
- The expected wait is long enough that repeated `/goal` wakeups would waste tokens, typically more than 10-15 minutes.
- There is no meaningful Codex work to do until a specific condition is reached.
- A read-only, lightweight, offline or remote-status check can prove `success`, `failure`, or `still running`.
- A maximum wait time can be estimated.

Do not use it when the task is short, interactive, requires frequent reasoning, or lacks a trustworthy stop condition.

## Workflow

1. **Define the stop state before waiting.** Identify the experiment/job identity, success condition, failure condition, and unknown/error states. Prefer experiment-owned signals: scheduler job ID, wrapper exit code, sentinel file, final manifest, completion marker, expected artifact plus checksum/metadata, or a known log line written only at successful completion.
2. **Avoid weak indirect signals.** Do not use CPU/GPU usage, server load, absence of file writes, or generic process counts as the only stop criterion. On shared servers, other users' tasks can make CPU/load signals misleading.
3. **Build a small checker.** Make it read-only, idempotent, fast, and narrow. It should inspect metadata/status, not download or process large intermediate data. Treat SSH/network/checker errors as `unknown` or `check_error`, never as success.
4. **Validate before blocking.** Run the checker once or a few times against the current state. Confirm it reports `waiting` for an active job and would report `success` only on the intended evidence. If validation is impossible, ask the user or choose a conservative timeout and report the uncertainty.
5. **Estimate wait bounds.** Set `MAX_WAIT` to expected duration plus buffer. Set `INTERVAL` according to experiment length: 1-5 min for medium jobs, 10-30 min for long jobs, up to 1 hour for very long jobs. Avoid 10s polling unless fast feedback is genuinely needed.
6. **Run a foreground blocking tool call.** Do not detach a daemon unless the user explicitly asks. Use the tool/harness timeout if available and set it slightly longer than the script's `MAX_WAIT`; also enforce `MAX_WAIT` inside the script.
7. **Resume safely.** After a tool call returns, session resumes, or network reconnects, audit logs/status/processes before doing anything else. If success is already proven, continue exactly once. If timeout occurred, report status and ask/decide whether to wait again. If a previous wait was interrupted but incomplete, restart the same wait with append-only logging.

## Recommended Script

Use `scripts/blocking_wait.py` when a command can classify the current state. Prefer writing a project-specific checker such as `check_experiment_status.py`, then invoke it through this wrapper.

Example pattern:

```bash
python /path/to/offline-poll-wait/scripts/blocking_wait.py   --label exp42   --check-cmd "python check_experiment_status.py --job-id 12345"   --success-regex "^SUCCESS$"   --failure-regex "^FAILED:"   --interval-seconds 600   --max-wait-seconds 28800   --check-timeout-seconds 60   --log-jsonl wait.exp42.jsonl
```

Exit codes:

- `0`: stop condition proved success.
- `2`: failure condition matched.
- `3`: checker repeatedly errored.
- `4`: ambiguous checker output matched conflicting conditions.
- `124`: maximum wait expired without success.

Use JSONL logs for long waits. They are append-only and survive interruptions better than repeatedly rewriting a JSON array.

## Checker Design Checklist

Read `references/checker-design.md` when the stop condition is not trivial. Always verify:

- **Identity:** The checker is observing the correct experiment/job, not any matching process on a shared server.
- **Success proof:** The success criterion cannot be produced by partial progress or another user's job.
- **Failure proof:** Known failure states stop the wait and avoid processing bad output.
- **Unknown handling:** Missing files, SSH failures, permission errors, and malformed output do not count as success.
- **Timeout:** `MAX_WAIT` is finite and defensible from expected runtime plus buffer.
- **Cost:** Each poll is lightweight and will not load the server or download large data.
- **Recovery:** Logs are append-only, and reruns first audit existing success before starting another wait.

## Prompt Snippet

When a `/goal` reaches a long wait point, use this wording internally:

```text
Use offline-poll-wait: start a foreground blocking tool call with a local read-only checker, append JSONL logs, poll at a conservative interval, and stop only when the experiment-specific success/failure condition is proven or MAX_WAIT expires. Do not inspect or process intermediate experiment data during the wait.
```
