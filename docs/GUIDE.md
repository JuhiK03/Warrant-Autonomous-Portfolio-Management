# Local Execution Guide

## Evaluation

```bash
make run
```

or:

```bash
python run.py run
```

Expected: `RESULT: PASS`, an intact ledger, zero trade-caused breaches and generated `out/report.html`.

## Dashboard

```bash
python run.py serve --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

## Docker

```bash
docker build -t warrant .
docker run --rm -p 8000:8000 -v warrant-data:/app/out warrant python run.py serve
```

Stop with `Ctrl+C`. The named volume preserves SQLite at `/app/out/ledger.db`.

## Tests and stress

```bash
python -m pytest -q
python run.py stress --runs 20
```

## Troubleshooting

- Run commands from the repository root.
- Use `WARRANT_PORT` or `--port` if 8000 is occupied.
- `/health` verifies server availability.
- `make` is optional: direct `python run.py` commands are cross-platform.
