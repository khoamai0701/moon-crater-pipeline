# Fine-tuning plan

Status: plan only. No training code exists yet.

## Goal

Count craters per region for a crater-density age map. Fake craters and missed craters both distort a count, so the headline score is **F1**, plus a detections-per-labeled-crater ratio close to 1. Crater-count dating uses only the sizes where the catalog is complete, so the scoring ignores smaller craters (Decision C).

## Rules

- All failure analysis and every decision uses the **validation split**.
- The **test split stays sealed** until one final old-versus-new comparison. `scripts/collect_detections.py test` already refuses to run without `--final`.
- **Experiment cap: three training runs in all:** two control runs (two seeds) and one targeted run. Nothing beyond that.
- Training runs on Colab. The Hugging Face token is read-only and lives in Colab's Secrets panel, never in a file in this repository.

## What we found on val (cutoff 0.30)

| Finding | Evidence |
|---|---|
| Most craters are small | 12,466 of 17,978 labeled craters (69%) are under 40 px |
| Many misses were detected, just under the cutoff | 2,986 of 5,567 misses (54%) had a detection below 0.30 |
| Background false positives dominate | 4,639 of 5,612 false positives (83%), 3,533 of them under 40 px |
| Many background errors may be real, unlabeled craters | Observed by eye on 20 random samples: about half looked real. With only 20 samples, "about half" could be anywhere from roughly 30% to 70%. |
| Dark edge areas are cast shadows, not no-data | A first reading was that the model draws boxes on black no-data edges. Checked and rejected: see the decision log. |
| No dramatic failure by size or terrain | Recall 0.68 to 0.75 and precision 0.60 to 0.73 across sizes; terrain gaps are within a few hundredths |

## What the model card says (huggingface.co/mvdelibas/ay-krater-lro-wac-yolo11s-v1)

- The model was trained on this dataset for **60 epochs at 640 px**. The card does not say how the val split was used.
- The labels come from the Robbins catalog, which is **complete only above about 2 km**. At 100 m/px that is about **20 px**. Smaller craters are unlabeled, so a real detection under about 20 px is scored as a false positive.
- Weights: the card lists license CC0 1.0 and adds that the YOLO11 architecture and training code come from Ultralytics (AGPL-3.0), "check that licence for your use case".

## Decision C: a size floor for scoring

**Rule:** a box counts only if `max(width, height) >= 20` px. It is applied to **both detections and labels, before matching**. The rule is written by the project owner as `passes_size_floor` in `size_floor.py`, and `--min-size` in `scripts/analyze_val_errors.py` applies it.

- Why: the labels start at about 20 px, so a real small crater cannot be told apart from a false one. The age map has the same need.
- Why the longer side: a crater sliced by a tile edge has one short side and is still a large crater, so it should count.
- Labels are "complete above about 2 km", so some craters just above 20 px may still be missing. We can check this on val by also trying 30 px and 40 px. That check is optional.

**Scoring is measured on val in two variants: without the floor and with it.** We record precision, recall, F1 and the detections-per-labeled ratio for each. Because C changes what is scored, it applies to the old model, the controls and the targeted model alike.

## Decision B: three fine-tuning runs on Colab

All start from the existing crater model (`ay_krater_yolo11s.pt`), train on the train split only, and score on val. The data file given to training has no `test` entry, so training cannot touch test.

| Run | Image size | Seed |
|---|---|---|
| **Control A** | 640 | 0 |
| **Control B** | 640 | 1 |
| **Targeted** | 960 | 0 |

Settings shared by all three:
- **30 epochs, patience 10**, and a checkpoint saved every epoch.
- **`lr0=0.001` with the optimizer set explicitly** (for example AdamW). With the default `optimizer=auto`, Ultralytics ignores `lr0` and chooses its own value, which would be 0.002 here.
- **`warmup_bias_lr=0.0`**, the one other change. The library default of 0.1 would start the bias weights at 100 times `lr0` during the 3 warmup epochs. Ultralytics' own `auto` mode sets it to 0 for the same reason.
- Everything else at default, including batch size 16. If 960 px runs out of GPU memory, the batch size will have to change for that run, and that will be recorded as a confound.

**What the targeted run changes:** the 960 px size upscales the same 640 px tiles. It adds **no new detail**; the pixels contain nothing they didn't before. It only makes craters larger relative to what the network can resolve, which may change how it detects small ones. The model must also be run at `imgsz=960` when it is used, so `detect()` and `collect_detections.py` need an image-size option and a weights option.

Estimates, not measurements: roughly 1 to 2 minutes per epoch at 640 on a free Colab GPU, and about 2.25 times that at 960 (the pixel count). Patience may end a run early.

**Which checkpoint stands for a run:** the `best.pt` that Ultralytics picks on val. It is chosen by its own mAP-based score, not by our F1, which avoids selecting on our own headline number.

## How we measure "the noise"

A difference between two models only means something if it is larger than the random variation we would see anyway. There are three sources.

1. **Which tiles are in val (sampling noise).** The 450 val tiles are one sample. We use a **paired bootstrap**: draw 450 tiles at random with replacement, compute F1 for both models on that same draw, and take the difference. Repeat 1,000 times. The 2.5th to 97.5th percentile of those differences is the noise interval. Tiles are the unit, because craters within a tile are not independent. Each model's best cutoff is chosen on the full val set first and held fixed in the draws; this is slightly optimistic, equally for both models.
2. **Which epoch we stop at (epoch jitter).** We evaluate each control's **last 5 epoch checkpoints** and record the range of F1.
3. **Which random seed (seed noise).** Control A and Control B differ only in seed, so the gap between them is a **crude** estimate. Two runs are too few for a reliable spread, and the doc does not pretend otherwise.

**Rule, fixed before any training:** the targeted run beats the controls only if both hold:
- the paired-bootstrap interval for (targeted minus the **better** control) F1 is entirely above 0, and
- that difference is larger than the largest of: the epoch-jitter range, and the gap between Control A and Control B.

## Success criteria and guardrails

- **Primary:** val F1 at **each model's own best cutoff**, by the rule above. A model's best cutoff is the one that maximizes val F1; if several are within 0.002, take the one whose detections-per-labeled ratio is closest to 1.
- **Reported next to it:** val F1 at the fixed cutoff 0.30.
- **Guardrails ("without hurting other cases"):** detections-per-labeled ratio stays between 0.9 and 1.1; no size or terrain group's recall or precision gets worse by more than its rough margin; duplicates stay near zero.
- **Final:** one run of the old model and one of the chosen new model on test, with `--final`. Report both at their own val-chosen cutoffs and at 0.30.

## Risks, stated up front

- **The control is "more epochs on seen data."** The model already trained on this exact train split for 60 epochs, so more training on it should give **little or no gain**. A flat result is the expected outcome, and the targeted run only counts as better if it beats it by the rule above.
- **A control that gets worse.** Even at `lr0=0.001`, extra training can disturb a model that is already trained. That would be a real result.
- **The val labels omit small craters.** Training treats an unlabeled crater as "not a crater", so fine-tuning on these labels can teach the model to ignore small ones. Decision C addresses the scoring side of this; it does not change what the model learns.
- **Colab limits.** The free tier is not guaranteed and sessions can disconnect. Checkpoints are saved every epoch.
- **Val gets "used up".** Every decision made on val makes it a slightly less independent judge. The cap on runs limits this.

## Steps in order

1. Decision C: write the rule and its tests, and measure the two scorings (with and without the floor) on val. No training.
2. Add `--weights` and `--imgsz` options to `collect_detections.py` and the detector.
3. Set up Colab: dataset download, Secrets token, the explicit optimizer, seeds.
4. Control A, then Control B. Evaluate the last 5 checkpoints of each for epoch jitter.
5. Targeted run (`imgsz=960`).
6. Compare on val by the rule above, with guardrails and by-size and by-terrain tables.
7. Model versioning: record the model and cutoff with every saved result.
8. CI check on a fixed small set of val tiles that fails if a model scores below the recorded baseline.
9. One final comparison on test, then update the README.

## Decision log

| Date | Decision | Made on |
|---|---|---|
| 2026-12-17 | Confidence cutoff 0.30 | val |
| 2026-12-18 | Add Decision C: a size floor (about 20 px) for scoring, measured on val with A | model card, val |
| 2026-12-18 | Use `lr0=0.001` for all runs, with the optimizer set explicitly | planning |
| 2026-12-18 | Run a second control seed, using the spare run of the cap | planning |
| 2026-12-18 | 30 epochs, patience 10 | planning |
| 2026-12-18 | Primary comparison at each model's own best val cutoff, with 0.30 reported next to it | planning |
| 2026-12-18 | `imgsz=960` described as upscaling with no new detail | planning |
| 2026-12-18 | **Rejected: Decision A**, a filter for boxes mostly over black pixels. Evidence: no no-data pixels in val (17 pixels at exactly 0 among 184 million, none in any edge-touching region at 2 or below), none in train (2,100 tiles) or in the downloaded region. The big dark edge areas are cast shadows with texture, and the darkest 10% of pixels inside labeled craters sit at 6 to 10. A "black" cutoff high enough to catch them would delete real shadowed craters. **Worth rechecking** if we ever run near the poles or the edge of the mosaic, where no-data may appear. | val, train, region |
| 2026-12-18 | Decision C rule: a box counts if `max(width, height) >= 20` px, applied to both detections and labels before matching. Scoring stays at two variants, with and without the floor. | val |
| 2026-12-18 | All model comparisons from now on use `--min-size 20` (the size floor from Decision C), including the paired bootstrap in `scripts/bootstrap_compare.py`. | val |
| 2026-12-18 | `warmup_bias_lr=0.0` for all runs: with an explicit AdamW the default 0.1 is 100 times `lr0`. A deviation from "everything else default". | Ultralytics source |
| 2026-12-18 | Training lives in `notebooks/finetune.ipynb` (Colab, saves to Drive, train and val only). `collect_detections.py` names output files after the run folder, so runs cannot overwrite each other. | planning |
