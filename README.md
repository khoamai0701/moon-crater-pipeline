# Moon crater pipeline

Detects craters in images of the Moon from NASA's Lunar Reconnaissance Orbiter, and measures how accurate the detections are. The goal is a fault-tolerant pipeline that processes many image tiles through a job queue.

![A lunar tile with detected craters outlined in red and labeled craters in green](docs/example_tile.png)

One test tile (`lay_test_0000`): 68 detections in red, 88 labeled craters in green. Image: LRO WAC mosaic, NASA/GSFC/Arizona State University.

## Status

- **Done:** detection, matching against labeled craters, evaluation on the test set
- **Done:** a Postgres job queue with an enqueue script and workers that can run side by side
- **Done:** crash recovery, using a time limit (lease) on each claim
- **Planned:** batching and backpressure, AWS deployment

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

## Job queue

With Docker running:

```sh
docker compose up -d --wait
docker compose exec -T db psql -U crater -d crater -v ON_ERROR_STOP=1 < db/schema.sql
docker compose exec -T db psql -U crater -d crater -v ON_ERROR_STOP=1 < db/002_add_offsets.sql
```

Then queue the test tiles and process them:

```sh
.venv/bin/python scripts/enqueue.py                   # add one job per test tile; safe to run again
.venv/bin/python scripts/worker.py                    # process pending tiles until none are left
.venv/bin/python scripts/show_tile.py lay_test_0000   # draw a finished tile and open it (macOS)
```

To process tiles in parallel, run `worker.py` in more than one terminal. Each worker claims a tile with `FOR UPDATE SKIP LOCKED`, so two workers don't take the same one.

If a worker is killed, its tile stays `processing` until the 5-minute lease expires. A running worker can then claim it again, up to 3 attempts in total; after that it is marked `failed`. A worker can only save a tile it still holds. A tile whose processing raises an error is marked `failed` right away.

With a tile left stuck by an interrupted worker, this checks the recovery rules and rolls back its changes:

```sh
.venv/bin/python scripts/check_recovery.py
```

Each row of the `tiles` table is one job, with a status of `pending`, `processing`, `done` or `failed`. The password in `docker-compose.yml` is for local development only.

## Why a job queue?

A plain loop keeps its progress and results in memory, so a crash partway through a large run loses them. The queue records each tile's status and result in Postgres, so finished work can survive a restart. Workers claim pending tiles from the queue. A tile left unfinished by a crash is picked up again once its lease expires.
