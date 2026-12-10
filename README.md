# CLMS

The Children's Location Monitoring System helps guardians monitor a child's device and receive alerts when it leaves or returns to a Safe Zone.

- **S1** collects GPS fixes from Arduino Cloud or replays CSV datasets, and posts them to the backend with a per-device key.
- **S2** runs the FastAPI backend, SQLite storage, and the geofence engine with two-fix confirmation.
- **S3** provides the guardian dashboard with a live map, zone status, Safe Zone management, and alert popups.
- **S4** provides authentication, owner and viewer authorization, device authentication, and the REST API.

![Guardian dashboard](docs/images/dashboard-owner.jpg)

More screenshots are in the [S3 report](docs/module-reports/S3-report.md#screenshots).

## Quick start

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt -r slot1/requirements.txt
cp slot1/.env.example slot1/.env
cd backend
../.venv/bin/python -m scripts.seed_data
../.venv/bin/python -m uvicorn app.main:app
```

Open <http://127.0.0.1:8000/>, sign in as `parent@demo.com` / `Demo1234!`, then send simulated GPS data from a second terminal:

```sh
cd slot1
../.venv/bin/python src/simulator.py --file data/test_normal_route.csv --interval 1.5
```

## Documentation

- [Handover to S5: integration, demo script, and troubleshooting](docs/handover-S5.md)
- [Backend setup, tests, and replay](backend/README.md)
- [Backend integration contract](docs/backend-contract.md)
- [S1 handover report](slot1/HANDOVER_REPORT.md)
- [S2 implementation report](docs/module-reports/S2-report.md)
- [S3 implementation report (Guardian Dashboard)](docs/module-reports/S3-report.md)
- [S4 implementation report (API & Security)](docs/module-reports/S4-report.md)
