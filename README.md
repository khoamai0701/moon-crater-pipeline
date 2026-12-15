# Moon crater pipeline

Detects craters in images of the Moon from NASA's Lunar Reconnaissance Orbiter, and measures how accurate the detections are. The goal is a fault-tolerant pipeline that processes many image tiles through a job queue.

## Status

- **Done:** detection, matching against labeled craters, evaluation on the test set
- **In progress:** a Postgres job queue (the database and table exist; no workers yet)
- **Planned:** workers, crash recovery, batching and backpressure, AWS deployment

## Results

On the 450 test tiles, with confidence ≥ 0.25 and IoU ≥ 0.5:

| Precision | Recall | Hits | Misses | False positives |
|---|---|---|---|---|
| 0.694 | 0.721 | 504 | 195 | 222 |

The model and dataset are by `mvdelibas` on Hugging Face, not trained or labeled by this project:

- [YOLO11s crater model](https://huggingface.co/mvdelibas/ay-krater-lro-wac-yolo11s-v1)
- [LRO WAC crater dataset](https://huggingface.co/datasets/mvdelibas/ay-krater-lro-wac-robbins-v1)

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

The scripts download the model and data they need on first run.

```sh
.venv/bin/python scripts/run_demo.py        # one tile; saves an annotated image to output/
.venv/bin/python scripts/evaluate_test.py   # the whole test set
.venv/bin/python -m pytest tests            # tests
```

## Job queue database

With Docker running:

```sh
docker compose up -d --wait
docker compose exec -T db psql -U crater -d crater -v ON_ERROR_STOP=1 < db/schema.sql
```

Each row of the `tiles` table is one job, with a status of `pending`, `processing`, `done` or `failed`. The password in `docker-compose.yml` is for local development only.

## Why a job queue?

A plain loop keeps its progress and results in memory, so a crash partway through a large run loses them. The queue records each tile's status and result in Postgres, so finished work can survive a restart. Once the workers are built, they are meant to claim pending tiles and retry ones left unfinished by a crash.
