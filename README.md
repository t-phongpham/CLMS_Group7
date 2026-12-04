# CLMS

The Children's Location Monitoring System helps guardians monitor a child's device and receive alerts when it leaves or returns to a Safe Zone.

The S2 prototype includes a FastAPI backend, SQLite device and Safe Zone storage, and a geofence engine that runs against simulated GPS fixes. S4 adds guardian authentication, authorization, and the REST API; S3 adds the guardian dashboard served by the same backend process.

- [Backend setup, tests, and replay](backend/README.md)
- [Backend integration contract for S1, S4, and S5](docs/backend-contract.md)
- [S2 implementation report and demo guide](docs/module-reports/S2-report.md)
- [S3 implementation report (Guardian Dashboard)](docs/module-reports/S3-report.md)
- [S4 implementation report (API & Security)](docs/module-reports/S4-report.md)
