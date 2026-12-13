"""Backup verification prototype.

Synthetic data only. Mock connectors only. No external action without approval.

Run from the project folder:
    python3 src/backup_check.py
    python3 src/backup_check.py --simulate-failure
    python3 src/backup_check.py --approve
"""
import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"

REQUIRED_FIELDS = ["backup_id", "system", "backup_date", "status", "size_mb"]
VALID_STATUSES = {"completed", "failed"}
MAX_ATTEMPTS = 3


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def field(row, name):
    """Return a field as a stripped string. Missing or empty becomes ''."""
    return (row.get(name) or "").strip()


def log_event(event, **details):
    """Append one line to the run log and print it."""
    OUTPUT_DIR.mkdir(exist_ok=True)
    record = {"time": now(), "event": event, **details}
    with open(OUTPUT_DIR / "run_log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")
    print(f"[{event}] {details}")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(filename, rows, fieldnames):
    OUTPUT_DIR.mkdir(exist_ok=True)
    with open(OUTPUT_DIR / filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


class MockBackupSource:
    """Stands in for a real backup catalogue. Can simulate transient failures."""

    def __init__(self, path, fail_first_n=0):
        self.path = path
        self.fail_first_n = fail_first_n
        self.calls = 0

    def read_rows(self):
        self.calls += 1
        if self.calls <= self.fail_first_n:
            raise OSError("simulated transient read failure")
        return read_csv(self.path)


def with_retries(step_name, func):
    """Call func up to MAX_ATTEMPTS times, logging each attempt. Then give up."""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = func()
            log_event("step_ok", step=step_name, attempt=attempt)
            return result
        except OSError as err:
            log_event("step_failed", step=step_name, attempt=attempt, error=str(err))
    log_event("step_gave_up", step=step_name, attempts=MAX_ATTEMPTS)
    raise RuntimeError(f"{step_name} failed after {MAX_ATTEMPTS} attempts")


def validate(row):
    """Return a list of problems with one row. An empty list means the row is valid."""
    problems = []
    for name in REQUIRED_FIELDS:
        if not field(row, name):
            problems.append(f"missing {name}")
    status = field(row, "status")
    if status and status not in VALID_STATUSES:
        problems.append(f"unknown status '{status}'")
    size = field(row, "size_mb")
    if size and not size.isdigit():
        problems.append("size_mb is not a whole number")
    date = field(row, "backup_date")
    if date:
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            problems.append("backup_date is not YYYY-MM-DD")
    return problems


def remove_duplicates(rows):
    """Keep the first row for each (system, backup_date). Repeats are returned separately."""
    seen, kept, duplicates = set(), [], []
    for row in rows:
        key = (field(row, "system"), field(row, "backup_date"))
        if key in seen:
            duplicates.append(row)
        else:
            seen.add(key)
            kept.append(row)
    return kept, duplicates


def decide(expected, valid, invalid, target_date):
    """Give each expected system one result for target_date: OK, FAILED, NEEDS_REVIEW or MISSING."""
    results = []
    for system in expected:
        def matches(rows):
            return [r for r in rows
                    if field(r, "system") == system and field(r, "backup_date") == target_date]

        valid_matches = matches(valid)
        invalid_matches = matches(invalid)
        completed = [r for r in valid_matches if field(r, "status") == "completed"]
        if completed:
            result, backup_id = "OK", field(completed[0], "backup_id")
        elif valid_matches:
            result, backup_id = "FAILED", field(valid_matches[0], "backup_id")
        elif invalid_matches:
            result, backup_id = "NEEDS_REVIEW", field(invalid_matches[0], "backup_id")
        else:
            result, backup_id = "MISSING", ""
        results.append({"system": system, "result": result, "backup_id": backup_id})
    return results


def send_mock_alert(alert):
    """Mock connector: writes the alert to a local file. Nothing leaves the machine."""
    OUTPUT_DIR.mkdir(exist_ok=True)
    with open(OUTPUT_DIR / "mock_outbox.log", "a", encoding="utf-8") as f:
        f.write(f"{now()} {json.dumps(alert)}\n")
    log_event("alert_sent_to_mock_outbox", items=len(alert["items"]))


def run(target_date, simulate_failure=False, approve=False):
    log_event("run_start", trigger="cli", target_date=target_date, approve=approve)

    expected = [field(r, "system") for r in read_csv(DATA_DIR / "expected_systems.csv")]
    source = MockBackupSource(DATA_DIR / "backup_metadata.csv",
                              fail_first_n=1 if simulate_failure else 0)
    try:
        rows = with_retries("read_backup_metadata", source.read_rows)
    except RuntimeError as err:
        log_event("run_aborted", reason=str(err))
        return 1

    valid, invalid = [], []
    for row in rows:
        problems = validate(row)
        if problems:
            invalid.append({**row, "problems": "; ".join(problems)})
        else:
            valid.append(row)

    valid, duplicates = remove_duplicates(valid)
    for row in duplicates:
        log_event("duplicate_skipped", backup_id=field(row, "backup_id"))
    for row in invalid:
        log_event("invalid_routed", backup_id=field(row, "backup_id"), problems=row["problems"])

    results = decide(expected, valid, invalid, target_date)
    write_csv("decisions.csv", results, ["system", "result", "backup_id"])
    write_csv("invalid_rows.csv", invalid, REQUIRED_FIELDS + ["problems"])
    for r in results:
        log_event("decision", **r)

    items = [r for r in results if r["result"] != "OK"]
    if not items:
        log_event("run_complete", alert="none needed")
        return 0

    alert = {"target_date": target_date, "status": "PENDING_APPROVAL", "items": items}
    if not approve:
        (OUTPUT_DIR / "alert_pending.json").write_text(json.dumps(alert, indent=2), encoding="utf-8")
        log_event("awaiting_approval", items=len(items), next_step="rerun with --approve")
        return 0

    alert["status"] = "APPROVED_SENT_TO_MOCK"
    (OUTPUT_DIR / "alert_pending.json").write_text(json.dumps(alert, indent=2), encoding="utf-8")
    send_mock_alert(alert)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Backup verification prototype (synthetic data).")
    parser.add_argument("--date", default="2026-12-12", help="target backup date, YYYY-MM-DD")
    parser.add_argument("--simulate-failure", action="store_true",
                        help="make the first read attempt fail, to test retries")
    parser.add_argument("--approve", action="store_true",
                        help="approve and send the alert to the mock outbox")
    args = parser.parse_args()
    return run(args.date, args.simulate_failure, args.approve)


if __name__ == "__main__":
    raise SystemExit(main())
