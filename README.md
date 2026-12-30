# Moon crater pipeline

[![tests](https://github.com/khoamai0701/moon-crater-pipeline/actions/workflows/tests.yml/badge.svg)](https://github.com/khoamai0701/moon-crater-pipeline/actions/workflows/tests.yml)

A fault-tolerant pipeline that detects craters on NASA Lunar Reconnaissance Orbiter (LRO) images of the Moon.

![Craters detected across a region of the Moon, outlined in red](docs/region_craters.jpg)

632 detections on a 2880 × 2880 px region (288 km on a side). Image: LRO WAC mosaic, NASA/GSFC/Arizona State University.

## Key numbers

- **One large region:** 64 overlapping tiles, 2,046 raw detections, 632 after removing overlap duplicates. This region has no answer key loaded, so 632 is a count, not an accuracy score.
- **Model accuracy** on 450 labeled test tiles (17,012 craters): precision 0.698, recall 0.734, F1 0.716, at confidence ≥ 0.30 and IoU ≥ 0.5.
- **Confidence cutoff 0.30**, chosen on the 450 validation tiles, where F1 is flat from 0.25 to 0.40 and 0.30 gives about as many detections as labeled craters. The cutoff was not tuned on the test split. On test the detections are 5% more than the labeled craters.
- **Speed:** one worker processes 450 tiles in about 45 s, roughly 0.1 s per tile, on a MacBook Pro (M1 Pro). Timed from the first claim to the last saved result, over three runs.
- **Parallel workers:** four containers sharing the queue split 450 tiles 112, 112, 113 and 113, and no tile was processed twice. They were not faster on one laptop, see the limitations.
- **Crash recovery:** a tile abandoned by a killed worker can be claimed again after 5 minutes, up to 3 attempts.

The model and dataset are by `mvdelibas`, not trained or labeled by this project: [YOLO11s crater model](https://huggingface.co/mvdelibas/ay-krater-lro-wac-yolo11s-v1), [LRO WAC crater dataset](https://huggingface.co/datasets/mvdelibas/ay-krater-lro-wac-robbins-v1).

## Flow

```mermaid
flowchart LR
    A[Big image] --> B[Cut into 64 tiles]
    B --> C[Producer]
    C -->|one pending row per tile| D[(Postgres tiles table)]
    D -->|claim| E[Workers run the model]
    E -->|save result| D
    D --> F[Merge]
    F --> G[One crater list]
```

## How it works

### The queue

Each tile is a row in a Postgres table, marked `pending`, `processing`, `done` or `failed`. A worker claims one pending row and marks it `processing` in a single statement. That statement uses `FOR UPDATE SKIP LOCKED`, so a second worker skips a row that is being claimed and takes the next one. Adding the same tile twice does nothing, so the producer is safe to run again.

### Crash recovery

A claim lasts 5 minutes. If a tile is still `processing` after that, another worker may claim it, up to 3 attempts in total, after which it is marked `failed`. A worker with nothing to claim keeps waiting while any tile is unfinished, so someone is there to pick up a dead worker's tile. A slow worker might finish after losing its claim, so a result is saved only if `claimed_by` still names that worker.

### Removing duplicates at tile edges

Tiles are 640 px wide and start every 320 px, so neighbors overlap by half. Each tile owns its middle 320 px, extended to the edge for tiles on the border of the image. A detection is kept only by the tile that owns its center. A crater up to 320 px (32 km) across is therefore whole inside the tile responsible for it.

### Which model made a result

`model.json` says which model is live: the Hugging Face repo and the exact commit, the SHA-256 of the weights file, the image size (640), the cutoff (0.30) and the validation scores it was chosen on. A worker downloads that commit, checks the hash and refuses to start if it differs, before it claims any tile. Every tile it finishes gets a `model_id` such as `c8a2ed55c87b-i640-c0.3` (weights hash, image size and cutoff), saved in the same update that marks the tile `done`. Changing any of the three changes the id. Rows finished before the column existed keep `model_id` NULL, because there is no way to know which model made them. `merge_region.py` stops with an error if a region's tiles come from more than one model.

### The eval gate

`scripts/gate_model.py` compares a candidate model with the live one on the validation split, with the 20 px size floor, and exits 0 for pass, 1 for fail and 2 if it could not run. A candidate passes only if its F1 beats the live model's by at least 0.01, the 95% paired-bootstrap interval of the difference is entirely above 0, and its detections per labeled crater stay between 0.9 and 1.1. Each side is scored at its own best cutoff. The test split is never used.

The gate rejects the two real candidates I tried: the `lr0=0.001` fine-tune (F1 0.651 against 0.700) and the 960 px fine-tune (0.698 against 0.700, no gain). Details are in [docs/finetune_plan.md](docs/finetune_plan.md).

## Results on AWS

On 2026-12-23 the pipeline ran on separate rented machines in one AWS region: Postgres on a `t3.small`, and each worker on its own `c7i-flex.large` (2 vCPUs, Intel, no GPU), reading tiles from S3.

### More workers, less time

The 450 test tiles, three runs each, in seconds from the first claim to the last save:

| Workers | Run 1 | Run 2 | Run 3 | Average | Speedup |
|---|---|---|---|---|---|
| 1 | 119.6 | 109.6 | 109.1 | 112.8 | 1.0× |
| 2 | 58.2 | 57.0 | 56.0 | 57.1 | 2.0× |
| 4 | 27.3 | 27.3 | 27.2 | 27.3 | 4.1× |

All nine runs found the same 17,886 crater detections, and no tile was processed twice.

These runs used `bench_worker.py`, a small wrapper that starts the normal `worker.py` with two differences: it loads the model before the clock starts, and it looks for new tiles every 0.2 s instead of every 5 s. Startup time is therefore not included. The machines were not equally fast, and a single machine did all the one-worker runs, which is the likely reason the speedup is slightly above 4.

### Losing a machine mid-run

With four workers running the normal `worker.py`, one was killed while it held a tile, and its machine was deleted. To be sure it died holding a tile, the worker was **frozen first** (`docker pause`), its row was checked, and it was then killed with `kill -9` while still frozen.

| Tile 118 | Before the kill | At the end |
|---|---|---|
| status | `processing` | `done` |
| claimed by | worker-1 | worker-4 |
| attempts | 1 | 2 |
| result saved | no | yes |

Worker-4 took the tile over 5 minutes 3 seconds after worker-1 had claimed it: the 5-minute lease, plus the wait until the next check. The other 449 tiles were already done, and the idle workers had stayed alive for this one. The run ended with all 450 tiles done and the same 17,886 crater detections.

### The Moon from 45° S to 45° N

On 2026-12-30 four workers processed all 26,166 tiles of this band in 28 minutes 30 seconds, for about $0.35 of machine time (an estimate). No tile failed and none was processed twice. The first 494 tiles were compared with the same tiles run on a Mac while the run was going: of 31,149 detections, one box differed, a near-tie between two boxes for the same crater.

After removing duplicates there are **248,660 crater detections of 2 km and up**. Another 137,397 smaller ones are saved but unreliable. These are detections, not confirmed craters. Against the Robbins catalog, for sizes from 2 to 30 km:

| | North | South |
|---|---|---|
| Catalog craters found | 72.6% | 70.6% |
| Detections that match a catalog crater | 79.1% | 79.1% |
| F1 | 0.757 | 0.746 |
| Kept twice | 0.07% | 0.07% |

The model was trained on labels from the same catalog, for most longitudes. The limits, set before scoring, and all results are in [docs/full_run_plan.md](docs/full_run_plan.md).

The commands, scripts and full results are in [docs/aws_plan.md](docs/aws_plan.md).

## Design choices

### Why Postgres instead of Redis or SQS?

I needed a database for the results as well as a to-do list for the workers. SQS or Redis could handle the list, but I would also need a separate database. With Postgres, saving a result and marking the tile `done` happen in one update, so the two can't disagree.

### Why a lease instead of heartbeats?

Each tile takes about 0.1 s, so a tile still unfinished after 5 minutes has probably lost its worker. A few minutes' delay on one tile doesn't matter here. If tiles took hours, the lease would have to be hours too, and I would switch to heartbeats.

### Why owned regions instead of IoU merging?

It is simpler: there is no overlap threshold to choose and no comparing of boxes, and a crater up to 320 px is whole in the tile that owns it. The downside is that near a boundary, two tiles can disagree about a crater's center, which can duplicate or drop it. I haven't measured which method is more accurate.

## Known limitations

- **Boundary wobble:** two tiles can place the same center on opposite sides of an ownership line, which duplicates the crater or drops it. In the region above, no two kept boxes overlap at IoU ≥ 0.5; dropped craters have not been measured.
- **Weaker on large craters:** on the test set, recall for craters 160 px and larger is 0.689, against 0.734 overall, and several large worn craters have no box in the image above. The dataset has no labels above 300 px (30 km).
- **Single point of failure:** the Postgres database. Workers recover from crashes; the database does not.
- **More workers on one laptop were slower:** four containers took 93 s for 450 tiles, against 45 s for one worker run directly. I haven't found the cause; they share the same CPU cores, and Docker on a Mac adds overhead. On separate machines, more workers were faster.
- **Weaker near 90° W:** the sunlight in the map changes sides there. 58.5% of catalog craters are found, against 71.5% in ordinary areas.
- **Uneven where the model never trained:** 73.8% and 71.2% of catalog craters found in two eastern areas, but 63.8% and 64.1% in two western ones. I don't know why yet.
- **Some craters are lost between tiles:** 1.4% of the catalog craters were seen by a tile, but not kept by the tile that owns the spot.
- **The gate is only partly checked in CI:** CI has no GPU, no weights and no validation images. It runs the gate's decision and the real bootstrap on committed per-tile counts from the real runs, and it checks `model.json` and the hash check. Whether the live weights really score what `model.json` says needs the weights and the validation tiles, so that runs on my Mac. A `--verify-live` mode that re-scores the live model is not written yet.
- **Old results have no model id:** the 514 tiles finished before `model_id` existed have it as NULL.
- **Only downloads are retried:** a download from S3 that fails for a temporary reason, such as a lost connection, gets 3 tries. Any other error marks the tile `failed` immediately.

## How to run it

Needs Python 3 and Docker.

```sh
git clone https://github.com/khoamai0701/moon-crater-pipeline.git
cd moon-crater-pipeline
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -c constraints.txt   # constraints.txt pins the exact versions

docker compose up -d --wait db    # the tiles table is created the first time it starts
```

Detect craters across the region:

```sh
.venv/bin/python scripts/download_region.py
.venv/bin/python scripts/cut_tiles.py
.venv/bin/python scripts/enqueue_region.py
.venv/bin/python scripts/worker.py          # run in several terminals to work in parallel
docker compose up worker --scale worker=4   # or run 4 workers in containers (the image is about 2.4 GB)
.venv/bin/python scripts/merge_region.py    # writes pictures and a crater list to output/
```

Measure accuracy, choose a cutoff and run the tests:

```sh
.venv/bin/python scripts/evaluate_test.py                 # the test split, at the cutoff in model.json
.venv/bin/python scripts/collect_detections.py val        # save every detection on the validation split
.venv/bin/python scripts/threshold_curve.py val           # precision, recall and F1 at each cutoff
.venv/bin/python scripts/gate_model.py --weights runs/<run>/weights/best.pt --imgsz 640   # candidate against the live model, val only
.venv/bin/python -m pytest tests
```

A database created before `model_id` existed needs the new column once: `docker compose exec -T db psql -U crater -d crater < db/003_add_model_id.sql`. A new database gets it automatically. Rebuild the worker image with `docker compose build worker` after changing `model.json`.

To read tiles from S3 instead of local files, set `TILES_BUCKET` to the bucket's name. A tile's key in the bucket is its `image_path`. A temporary download error gets 3 tries. On an Apple Silicon Mac, build an image for Intel machines with `docker buildx build --platform linux/amd64 --load -t moon-pipeline-worker:amd64 .`.

## License

The code is licensed under [AGPL-3.0](LICENSE), the same license as [Ultralytics](https://github.com/ultralytics/ultralytics), which it imports.

The model weights and the dataset are by `mvdelibas` and are listed as CC0 1.0 on their Hugging Face pages. The model card also notes that the YOLO11 architecture and training code come from Ultralytics (AGPL-3.0) and asks users to check that license for their own use.
