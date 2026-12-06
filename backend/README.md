# CLMS backend

## Run on localhost

Use Python 3.11 or later. Run these commands from the repository root in PowerShell.

```powershell
python -m venv .venv
cd backend
& ../.venv/Scripts/python.exe -m pip install -r requirements.txt
& ../.venv/Scripts/python.exe -m app.database.init_db
& ../.venv/Scripts/python.exe -m scripts.seed_data
& ../.venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

On macOS or Linux, use `../.venv/bin/python` for the commands after `cd backend`. The backend reads environment variables and an optional `backend/.env`. Copy [the example](.env.example) to `.env` to customize settings. The default SQLite file is `backend/clms.db`. Uvicorn also creates missing tables at startup, and rerunning the seed command preserves existing demo records.

- [Health check](http://127.0.0.1:8000/health)
- [Swagger UI](http://127.0.0.1:8000/docs)
- [Guardian dashboard](http://127.0.0.1:8000/) — served from `../frontend`. Sign in with the seeded guardian: `parent@demo.com` / `Demo1234!`.

Run one backend worker so fixes, geofence state, and alerts share the same process. A reload or restart clears the process-local state.

## Replay simulated fixes and run tests

Open a separate terminal in `backend`.

```powershell
& ../.venv/Scripts/python.exe -m scripts.replay_mock_data
& ../.venv/Scripts/python.exe -m scripts.replay_mock_data --real-time
& ../.venv/Scripts/python.exe -m pytest -q
```

The replay command seeds a fresh in-memory SQLite database with `D001` and the 100 m School zone for each run. It calls S2 services directly and prints classification, confirmed state, pending count, and generated events. The default replay runs without sleeps, and `--real-time` follows the sample's 30-second timeline. Use `--csv PATH` to select a different simulated CSV. The sample creates one `GEOFENCE_EXIT` at F004 and one `GEOFENCE_ENTER` at F007.

Place private GPS files in the ignored `private_data/` directory. The repository sample is simulated, including the accuracy, battery, and SOS values.

See the [backend contract](../docs/backend-contract.md) for typed interfaces and the [S2](../docs/module-reports/S2-report.md), [S3](../docs/module-reports/S3-report.md), and [S4](../docs/module-reports/S4-report.md) module reports for traceability, test results, and demo guides.
