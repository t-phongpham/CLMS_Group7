# CLMS backend

## Run on localhost

Use Python 3.11 or later. Run these commands from the repository root.

macOS or Linux:

```sh
python3 -m venv .venv
cd backend
../.venv/bin/python -m pip install -r requirements.txt
../.venv/bin/python -m scripts.seed_data
../.venv/bin/python -m uvicorn app.main:app --reload
```

Windows PowerShell:

```powershell
python -m venv .venv
cd backend
& ../.venv/Scripts/python.exe -m pip install -r requirements.txt
& ../.venv/Scripts/python.exe -m scripts.seed_data
& ../.venv/Scripts/python.exe -m uvicorn app.main:app --reload
```

The backend reads environment variables and an optional `backend/.env`. Copy [the example](.env.example) to `.env` to customize settings. The default SQLite file is `backend/clms.db`. Startup creates missing tables and migrates databases from earlier versions. Rerunning the seed command preserves existing records.

- [Guardian dashboard](http://127.0.0.1:8000/)
- [Swagger UI](http://127.0.0.1:8000/docs)
- [Health check](http://127.0.0.1:8000/health)

| Seeded record | Value |
| --- | --- |
| Device | `D001`, device key `clms-demo-d001-device-key` |
| Safe Zones | School, 100 m around 10.7700, 106.6600, and HCMUT Campus, 200 m around 10.7730, 106.6590 |
| Owner guardian | `parent@demo.com` / `Demo1234!` |
| Viewer guardian | `viewer@demo.com` / `Viewer1234!` |

Rotate a device key with `python -m scripts.issue_device_key D001`. The new key is printed once and the old key stops working.

Run one backend worker so fixes, geofence state, and alerts share the same process. A reload or restart clears the process-local state.

## Send location fixes

Devices post normalized fixes to `POST /api/v1/devices/{device_id}/locations` with the `X-Device-Key` header. The S1 simulator does this for you:

```sh
cd slot1
../.venv/bin/python src/simulator.py --file data/test_normal_route.csv --interval 1.5 --device-key clms-demo-d001-device-key
```

The response is the S2 `ProcessingResult`. `ACCEPTED` and `DUPLICATE` return 200, rejected measurements return 422, and a bad device key returns 401.

## Replay simulated fixes and run tests

Open a separate terminal in `backend`.

```sh
../.venv/bin/python -m scripts.replay_mock_data
../.venv/bin/python -m scripts.replay_mock_data --real-time
../.venv/bin/python -m pytest -q
```

The replay command seeds a fresh in-memory SQLite database with `D001` and the School zone for each run, and calls S2 services directly without HTTP. The sample creates one `GEOFENCE_EXIT` at F004 and one `GEOFENCE_ENTER` at F007. Use `--csv PATH` to select a different CSV.

Place private GPS files in the ignored `private_data/` directory.

See the [backend contract](../docs/backend-contract.md), the [S5 handover](../docs/handover-S5.md), and the [S2](../docs/module-reports/S2-report.md), [S3](../docs/module-reports/S3-report.md), and [S4](../docs/module-reports/S4-report.md) reports.
