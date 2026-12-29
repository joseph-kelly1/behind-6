# Automated computer handoff check

This check exercises the application backup and restore endpoints with synthetic data. It creates a short, distinct MP4 with the PyAV helper in `e2e/make_synthetic.py`, uploads it through `/api/video`, and then creates two separate temporary data directories for the clubs. It also starts a new destination app after restore to check that the restored film remains available.

## Run

From the repository root:

```sh
.venv/bin/python -m pytest -q server/test_handoff.py
```

The test uses the checked-in fictional season fixtures and the generated sample match film. It calls local FastAPI endpoints through the test client. It does not use live credentials, network services, or user data.

## Coverage

The check backs up a reviewed club match with film through `/api/backup`, then restores it through `/api/restore` into a separately initialized destination club. It checks reviewed rally and contact data, match CSV rows, and that a history snapshot with the source-specific title remains available through `/api/history/{revision}`. It compares the full source and destination playback responses before and after creating a new app and store for the destination.

It imports both sample season files through `/api/season/import`, exports the season, restores the bundle through `/api/season/restore` as the destination admin, and checks the match count and report totals. It also checks that a damaged archive fails without changing the destination project, destination members and permissions stay in place, and source member identities and provider grants do not appear in the destination.

This is an automated software check. It does not test the physical transfer of a computer, files copied by an operator, operating system accounts, or device security. Follow the release handoff procedure separately for those tasks.
