# Checker Design Reference

Use this reference when designing a stop condition for a long experiment wait.

## Prefer Strong Signals

Use signals owned by the experiment or scheduler:

- Scheduler status for a specific job ID: Slurm `sacct`/`squeue`, PBS `qstat`, Kubernetes `kubectl job`, systemd unit state, or a cloud batch API.
- A wrapper script that writes `SUCCESS` or `FAILED` only after checking the real command exit code.
- A final manifest, done sentinel, checksum, or metadata file written atomically at completion.
- A log line that is unique to successful completion and cannot appear during startup or partial progress.
- Expected output artifacts plus completion metadata, not artifact existence alone.

## Avoid Weak Signals As Sole Criteria

Do not rely only on:

- CPU/GPU utilization or system load. Shared servers may be busy because of other users.
- A process name match without a job ID, PID file, or owner check.
- File existence when the file can be created before completion.
- No recent file writes; a job can be stuck, slow, buffering, or writing elsewhere.
- SSH connectivity or lack of connectivity.
- Partial metrics, partial checkpoints, or temporary logs.

Weak signals may support a diagnosis, but should not be the only success condition.

## Classify States Explicitly

A good checker distinguishes:

- `success`: downstream work is safe to start.
- `failure`: the experiment ended badly; do not process output as success.
- `waiting`: still running or not yet complete.
- `unknown`: status could not be determined.
- `check_error`: checker itself failed, timed out, or could not reach the source.

Treat `unknown` and `check_error` as non-success. Stop only if repeated checker errors indicate the wait workflow itself is unsafe.

## Validate The Checker

Before a long blocking wait:

1. Run the checker once on the current job and inspect stdout, stderr, and exit code.
2. Confirm the command is read-only and fast.
3. Confirm the checker is pointed at the exact job/experiment ID.
4. If possible, test against a known completed job or a small dummy job.
5. Check that malformed/missing status does not match the success regex.
6. Use anchored regexes such as `^SUCCESS$` instead of broad matches such as `done`.

## Time And Polling Heuristics

Pick intervals that match the experiment scale:

- 5-30 minute jobs: poll every 30-60 seconds.
- 30 minute to 4 hour jobs: poll every 2-5 minutes.
- 4-24 hour jobs: poll every 10-30 minutes.
- Multi-day jobs: poll every 30-60 minutes unless the user needs faster reaction.

Set maximum wait to expected runtime plus a buffer, often 1.2x to 1.5x, or a fixed margin for predictable experiments. If the maximum wait expires, report timeout and current evidence; do not silently declare the experiment failed unless failure was proven.

## Recovery After Interruptions

When Codex resumes after network issues, CLI restarts, or tool errors:

1. Inspect the JSONL log tail.
2. Run one fresh checker pass.
3. Look for an existing success/failure record before starting another wait.
4. If still waiting and the user's objective still requires waiting, start another foreground wait that appends to the same log.
5. Never process experimental data twice without verifying whether downstream steps already ran.
