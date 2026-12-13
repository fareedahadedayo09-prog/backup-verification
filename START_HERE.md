# START HERE: Backup Verification Prototype (AUTO-044)

Follow these steps in order. Total time is about one hour. Every file in this project is synthetic. Nothing connects to a real system.

## 1. Check your setup (2 minutes)

You need Python 3.8 or newer.

```bash
python3 --version
```

If you get "command not found," install Python from https://www.python.org/downloads/ and reopen your terminal. On Windows, try `python` in place of `python3`.

## 2. Open the project folder (1 minute)

Unzip the project, then open a terminal inside the `backup-verification` folder:

```bash
cd backup-verification
ls
```

You should see: `START_HERE.md`, `data/`, `src/`, `tests/`, `docs/`.

## 3. Run the tests (5 minutes)

```bash
python3 -m unittest -v tests/test_backup_check.py
```

**Expected:** the last line says `OK` and `Ran 9 tests`. Each test checks one rule:

| Test | What it checks |
|---|---|
| T1 | A normal row passes validation |
| T2 | A row with no status is rejected |
| T3 | An unknown status is rejected |
| T4 | A badly formatted date is rejected |
| T5 | A repeated backup is marked as a duplicate, and the first copy is kept |
| T6 | Each system gets the right result: OK, FAILED, NEEDS_REVIEW, or MISSING |
| T7 | A temporary failure is retried and then succeeds |
| T8 | Retries stop at the limit, and the program doesn't loop forever |
| T9 | The full run on the real synthetic data gives the expected results |

## 4. Run the normal scenario (5 minutes)

```bash
python3 src/backup_check.py
```

**Expected output** (the log lines are printed in this order):
- `step_ok`: the metadata was read on attempt 1.
- `duplicate_skipped`: B004 is a repeat of crm-db's backup and is skipped.
- `invalid_routed`: B005 is rejected because its status is missing.
- Five `decision` lines, one per expected system.
- `awaiting_approval`: three systems need action, and the alert is held for a person to approve. Nothing is sent.

**Check the results files in `output/`:**
- `decisions.csv` should show:
  ```
  crm-db,OK,B001
  billing-db,OK,B002
  file-store,FAILED,B003
  hr-db,NEEDS_REVIEW,B005
  web-assets,MISSING,
  ```
- `invalid_rows.csv` should show B005 with the problem `missing status`.
- `alert_pending.json` holds the alert, waiting for approval.
- `run_log.jsonl` is the full log of every run.

## 5. Run the failure and recovery scenario (5 minutes)

```bash
python3 src/backup_check.py --simulate-failure
```

**Expected:** the first `step_failed` appears, then `step_ok` on attempt 2. The retry worked. Open `output/run_log.jsonl` to see both entries.

If the first read fails on every attempt, the program stops with `run_aborted` and exits with an error code. The unit test T8 checks this.

## 6. Run the approval scenario (5 minutes)

```bash
python3 src/backup_check.py --approve
```

**Expected:** `alert_sent_to_mock_outbox` appears. The alert is written to `output/mock_outbox.log`. It is only written to a local file, so nothing is sent to anyone.

This is the only path that sends the alert, and it runs only when you add `--approve`.

## 7. Check repeated events (3 minutes)

```bash
python3 src/backup_check.py
python3 src/backup_check.py
```

**Expected:** `output/decisions.csv` is the same after both runs. Each run adds lines to `run_log.jsonl`, but the decisions don't change. The brief asks for repeated events to be handled as documented, so this is the result to point to.

## 8. Save to Git (5 minutes)

```bash
git add -A
git commit -m "Backup verification prototype with tests and mock connectors"
```

Your GitHub repository is the remaining step:
1. Create an empty repository on GitHub, named for example `backup-verification`. Leave the "add README" options unticked.
2. Run the two commands GitHub shows you under "push an existing repository." They look like:
   ```bash
   git remote add origin https://github.com/YOUR-USERNAME/backup-verification.git
   git branch -M main
   git push -u origin main
   ```

## 9. Before you submit

- **Secrets:** this project has no passwords, keys, or personal data. Check with `grep -ri "password\|token\|api_key" .` The result should be empty.
- **Outputs:** the `output/` folder is ignored by Git. It is created when you run the program.

## Notes for your write-up

**The rule:** a system is OK only if it has a `completed` backup dated for the target day. A `failed` backup counts as FAILED, a missing row counts as MISSING, and a bad row that might belong to a system counts as NEEDS_REVIEW.

**Limitations to state in your notes:**
- The data is synthetic and the expected-systems list is hardcoded in a CSV file.
- The approval step is a command-line flag. A real system would need an identity check for the approver.
- The mock outbox is a local file, not a real alert channel.
- Only one target date is checked per run.

## Still to do after this hour

1. Write the implementation notes (approach, tools, key features, limitations). Use the notes above as a starting point.
2. Build the PowerPoint deck. Suggested slides: problem, workflow diagram (trigger → validate → decide → log → approval → mock action), the three test scenarios with their results, and the limitations.
3. Recheck the acceptance checks against the brief.
