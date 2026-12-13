# Implementation Notes: Backup Verification Prototype (AUTO-044)

## Purpose

This prototype checks sample backup metadata for a target date and flags any expected system whose backup is missing, failed, or needs review. It runs entirely on synthetic data with mock connectors. No real system, account, or credential is used.

## Approach

The program runs as one linear pipeline, started from the command line:

1. **Trigger:** a command-line run, with an optional target date (default 2026-12-12).
2. **Load:** read the backup metadata through a mock source. A retry wrapper calls it up to 3 times and logs each attempt.
3. **Validate:** check each row for required fields, a known status (`completed` or `failed`), a whole-number size, and a `YYYY-MM-DD` date. Rows that fail are kept with their reasons, not dropped.
4. **Deduplicate:** keep the first row for each system and date. Later repeats are logged as skipped.
5. **Decide:** give each expected system one result for the target date:
   - `OK`: a valid completed backup exists.
   - `FAILED`: a valid backup exists, but its status is failed.
   - `NEEDS_REVIEW`: no valid backup, but an invalid row exists for that system and date.
   - `MISSING`: no row exists.
6. **Log and write outputs:** every event is appended to `run_log.jsonl`. Decisions go to `decisions.csv`, and invalid rows go to `invalid_rows.csv`.
7. **Approval gate:** if any result is not `OK`, the alert is written to `alert_pending.json` with status `PENDING_APPROVAL`. It is sent only when the command is run with `--approve`, and then only to a local mock outbox file.

## Tools

- **Python 3**, standard library only (`csv`, `json`, `argparse`, `datetime`, `pathlib`, `unittest`). No packages to install.
- **CSV files** as the synthetic backup log and the expected-systems list.
- **Mock connectors:** the backup source, which can simulate a transient failure, and the alert outbox, which is a local file.
- **Git and GitHub** for version control and submission.

## Key Features

- **Explicit trigger** through the command line, with a named target date.
- **Validation** that rejects bad rows and records why.
- **Duplicate handling** that keeps the first record and logs the rest.
- **Four-state decision** per system, so a bad record is routed for review rather than trusted.
- **Bounded retries:** at most 3 attempts, then the run stops and logs the failure.
- **Human approval gate:** nothing leaves the machine without an explicit `--approve`.
- **Logged output** for every run, so each decision can be traced.
- **Nine automated tests** covering validation, duplicates, decision rules, retries, and an end-to-end run.

## How to Run

See `START_HERE.md` for full steps. In short:

    python3 -m unittest -v tests/test_backup_check.py
    python3 src/backup_check.py
    python3 src/backup_check.py --simulate-failure
    python3 src/backup_check.py --approve

## Test Results

### Automated tests (`tests/test_backup_check.py`)

Result: **Ran 9 tests, OK (9 of 9 passed).** Run on 13 December 2026 on my Mac.

| Test | What it checks | Result |
|---|---|---|
| T1 | A normal row passes validation | Pass |
| T2 | A row with no status is rejected | Pass |
| T3 | An unknown status is rejected | Pass |
| T4 | A badly formatted date is rejected | Pass |
| T5 | A repeated backup is a duplicate, and the first copy is kept | Pass |
| T6 | Each system gets the right result (OK, FAILED, NEEDS_REVIEW, MISSING) | Pass |
| T7 | A temporary failure is retried and then succeeds | Pass |
| T8 | Retries stop at the limit (3 attempts) | Pass |
| T9 | The full run on the synthetic data gives the expected results | Pass |

### Scenario runs

| Scenario | Command | Expected | Observed |
|---|---|---|---|
| Normal run | `python3 src/backup_check.py` | Decisions written; alert held for approval | As expected |
| Simulated failure | `python3 src/backup_check.py --simulate-failure` | First read fails, retry succeeds | As expected: attempt 1 failed, attempt 2 succeeded |
| Repeated events | Run the normal command twice | Same decisions both times | As expected |
| Approval | `python3 src/backup_check.py --approve` | Alert goes to mock outbox only | As expected |

### Results on the synthetic data

| System | Result | Backup |
|---|---|---|
| crm-db | OK | B001 |
| billing-db | OK | B002 |
| file-store | FAILED | B003 |
| hr-db | NEEDS_REVIEW | B005 |
| web-assets | MISSING | (none) |

B004 is skipped as a duplicate of crm-db. B005 is rejected because its status is missing.

## Limitations

- The data is synthetic, and the expected-systems list is a fixed CSV file.
- Only one target date is checked per run.
- The approval is a command-line flag, not an identity check. A real system would need proper authorization.
- **Running `--approve` again resends the alert.** During testing, the alert was sent twice to the mock outbox. The program doesn't check whether an alert was already sent.
- The mock outbox is a local file. No real alert channel is connected.
- The duplicate rule uses system and date only. A real system might need backup IDs or timestamps.

## AI Assistance

This prototype was built with AI assistance (Claude), which wrote the first version of the code, tests, and documentation. I reviewed the code, ran the tests and scenarios on my own machine, and can explain how each part works.