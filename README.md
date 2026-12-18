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

A claim lasts 5 minutes. If a tile is still `processing` after that, another worker may claim it, up to 3 attempts in total, after which it is marked `failed`. A slow worker might finish after losing its claim, so a result is saved only if `claimed_by` still names that worker.

### Removing duplicates at tile edges

Tiles are 640 px wide and start every 320 px, so neighbors overlap by half. Each tile owns its middle 320 px, extended to the edge for tiles on the border of the image. A detection is kept only by the tile that owns its center. A crater up to 320 px (32 km) across is therefore whole inside the tile responsible for it.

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
- **More workers on one laptop were slower:** four containers took 93 s for 450 tiles, against 45 s for one worker run directly. I haven't found the cause; they share the same CPU cores, and Docker on a Mac adds overhead.
- **One laptop so far:** the database and workers have only run on a single machine.
- **Errors are not retried:** a tile whose processing raises an error is marked `failed` immediately.

## How to run it

Needs Python 3 and Docker.

```sh
git clone https://github.com/khoamai0701/moon-crater-pipeline.git
cd moon-crater-pipeline
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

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
.venv/bin/python scripts/evaluate_test.py                 # the test split, at the cutoff in config.py
.venv/bin/python scripts/collect_detections.py val        # save every detection on the validation split
.venv/bin/python scripts/threshold_curve.py val           # precision, recall and F1 at each cutoff
.venv/bin/python -m pytest tests
```

## License

The code is licensed under [AGPL-3.0](LICENSE), the same license as [Ultralytics](https://github.com/ultralytics/ultralytics), which it imports.

The model weights and the dataset are by `mvdelibas` and are listed as CC0 1.0 on their Hugging Face pages. The model card also notes that the YOLO11 architecture and training code come from Ultralytics (AGPL-3.0) and asks users to check that license for their own use.
