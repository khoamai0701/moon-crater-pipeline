# Fine-tuning plan

Status: **fine-tuning is closed (2026-12-21).** The first recipe (`lr0=0.001`) was run once, scored, and retired. Under the new recipe (`lr0=0.0001`) the 640 control scored level with the original, and the 960 run did not meet the adoption rule, so **960 is not adopted**. The model stays the original published model, at 640 px and cutoff 0.30. Test stays sealed. Model versioning and the eval gate are built (2026-12-22). See the decision log.

## Goal

Count craters per region for a crater-density age map. Fake craters and missed craters both distort a count, so the headline score is **F1**, plus a detections-per-labeled-crater ratio close to 1. Crater-count dating uses only the sizes where the catalog is complete, so the scoring ignores smaller craters (Decision C).

## Rules

- All failure analysis and every decision uses the **validation split**.
- The **test split stays sealed** until one final old-versus-new comparison. `scripts/collect_detections.py test` already refuses to run without `--final`.
- **Experiment cap (revised 2026-12-18).** Under the first recipe (`lr0=0.001`), Control A finished and Control B was started and abandoned. The new recipe (`lr0=0.0001`) gets **exactly two runs: one control and one targeted. Nothing beyond that.** That makes four training runs started in all, one of them abandoned.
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

## Which inference path counts (train/serve skew)

**All comparisons use the pipeline's own path:** `scripts/collect_detections.py`, which calls `detect()`, which calls `model.predict` on each tile at its own size (640 px, no padding). This is the path the worker and the age map use. **Never `model.val()`.**

Why, found 2026-12-18. Ultralytics' validation pads each batch to `ceil(640/32 + 0.5) * 32 = 672` px (`pad=0.5` in `ultralytics/data/build.py`, the batch shapes in `ultralytics/data/base.py`). The pipeline feeds 640. Same weights, same 450 val tiles:

- `val()` outputs about 6,000 more boxes (at confidence 0.05 or more): 51,203 against 45,231 for the original, 42,929 against 36,663 for Control A. Only 79% (original) and 75% (Control A) of the pipeline's boxes also appear in `val()`'s output (IoU above 0.9).
- On 12 tiles, `predict` on a copy padded to 672 px reproduces 85 to 87% of `val()`'s boxes, against 65 to 72% unpadded. Padding explains most of the difference, **not all; the remainder is not pinned down.**
- Our F1 (20 px floor, best cutoff on a 0.05 grid), pipeline path against `val()` path: original 0.700 against 0.712, Control A 0.651 against 0.700. The gap between the models is -0.049 on the pipeline path and -0.012 on the `val()` path.
- Control A is much more sensitive to the path than the original. The cause is untested; one guess is that the fine-tune leans on the gray padding.

This is **train/serve skew**: Ultralytics' per-epoch validation, its choice of `best.pt` and the mAP in its logs all run on the padded path, while the pipeline serves unpadded input. A checkpoint that is best on one path is not necessarily best on the other, so Ultralytics' mAP never decides anything here. Whether to run the pipeline padded, or to train with matching input, is **not decided**.

## Decision B: two fine-tuning runs on Colab (revised 2026-12-18)

**The first recipe (`lr0=0.001`) is retired.**
- **Control A** (seed 0, 640) finished. Its val mAP50 swung between 0.555 and 0.765 from one epoch to the next. The best epoch was 6, and training stopped at epoch 16 (patience 10). On the pipeline path with the 20 px floor, its best val F1 was 0.651 (at cutoff 0.20), against 0.700 for the original (at 0.30); the bootstrap interval for the difference was -0.054 to -0.043.
- **Control B** (seed 1) was started. Its folder in the downloaded zip has no results file and no weights, so it is **not verified from files**. The project owner reports from the Colab log that it bounced the same way and peaked by epoch 2 to 6.
- Reading: the recipe is unstable, so this is a recipe fix and not score-tuning. One new value is tried, chosen from the shape of the training curve. It was chosen after seeing Control A's val F1 below the original's, so val has been used for this decision.

**New recipe: `lr0=0.0001`, everything else the same.** All start from the existing crater model (`ay_krater_yolo11s.pt`), train on the train split only, and score on val. The data file given to training has no `test` entry, so training cannot touch test.

| Run | Image size | Seed | Run folder on Drive |
|---|---|---|---|
| **Control** | 640 | 0 | `seed0_img640_lr0.0001` |
| **Targeted** | 960 | 0 | `seed0_img960_lr0.0001` |

The notebook adds the learning rate to the run name, so the old `seed0_img640` folder is never overwritten.

Settings shared by both:
- **30 epochs, patience 10**, and a checkpoint saved every epoch.
- **`lr0=0.0001` with the optimizer set explicitly to AdamW.** With the default `optimizer=auto`, Ultralytics ignores `lr0` and chooses its own value, which would be 0.002 here.
- **`warmup_bias_lr=0.0`**, the one other change from the defaults. The library default of 0.1 would start the bias weights at 1,000 times `lr0` during the 3 warmup epochs. Ultralytics' own `auto` mode sets it to 0 for the same reason.
- Everything else at default, including batch size 16. If 960 px runs out of GPU memory, the batch size will have to change for that run, and that will be recorded as a confound.

**What the targeted run changes:** the 960 px size upscales the same 640 px tiles. It adds **no new detail**; the pixels contain nothing they didn't before. It only makes craters larger relative to what the network can resolve, which may change how it detects small ones. The model must also be run at `imgsz=960` when it is used, so `detect()` and `collect_detections.py` need an image-size option and a weights option.

Estimates, not measurements: roughly 1 to 2 minutes per epoch at 640 on a free Colab GPU, and about 2.25 times that at 960 (the pixel count). Patience may end a run early.

**Which checkpoint stands for a run:** the `best.pt` that Ultralytics picks on val. It is chosen by its own mAP-based score, not by our F1, which avoids selecting on our own headline number. That score is measured on the padded path (see above), so it is only a starting point: the last 5 epoch checkpoints are also scored on the pipeline path.

## How we measure "the noise"

A difference between two models only means something if it is larger than the random variation we would see anyway. There are three sources.

1. **Which tiles are in val (sampling noise).** The 450 val tiles are one sample. We use a **paired bootstrap**: draw 450 tiles at random with replacement, compute F1 for both models on that same draw, and take the difference. Repeat 1,000 times. The 2.5th to 97.5th percentile of those differences is the noise interval. Tiles are the unit, because craters within a tile are not independent. Each model's best cutoff is chosen on the full val set first and held fixed in the draws; this is slightly optimistic, equally for both models.
2. **Which epoch we stop at (epoch jitter).** We evaluate each run's **last 5 epoch checkpoints** on the pipeline path and record the range of F1. Under the retired recipe the per-epoch val mAP50 swung by more than 0.2, so this source can be large. **Measured for the new control** (2026-12-21; `epoch25.pt` to `epoch29.pt`, val, pipeline path, 20 px floor): F1 ranges from 0.7009 to 0.7022 at each checkpoint's own best cutoff, a jitter of **0.0013** (0.0007 at the fixed cutoff 0.30). The targeted run's jitter is measured the same way when it finishes.
3. **Which random seed (seed noise).** With one run per setting, **seed noise at `lr0=0.0001` is unmeasured**: the only two-seed evidence comes from the retired recipe, which is not comparable. Results are stated with that gap, not corrected for it.

**Rule:** the targeted run beats the control only if both hold:
- the paired-bootstrap interval for (targeted minus control) F1 is entirely above 0, and
- that difference is larger than the epoch-jitter range (the larger of the two runs' ranges).

The earlier version of this rule also compared against the gap between two control seeds. With the second seed dropped, that part is gone.

## Adoption rule for 960 px

Running at 960 px means processing **2.25 times the pixels per tile**, so a small gain is not worth the extra compute and time. The rule, set before the targeted run's result is seen:

- **Adopt 960 only if its val F1 beats both the original model and the 640 control by at least 0.01.** F1 is measured at each model's own best cutoff, on the pipeline path, with the 20 px floor, with `best.pt` standing for each run.
- A smaller gain, even a statistically real one, is **reported but not adopted**.
- This is on top of the rule above: the margin is the practical bar, and the bootstrap interval and the epoch jitter still have to clear zero and 0.0013 respectively. A 0.01 margin is well above both, so in practice the margin is the binding part.

Reference values at the time of writing (val, pipeline path, 20 px floor, each at its own best cutoff): original **0.6995**, 640 control `best.pt` **0.7009**. The targeted run therefore needs an F1 of at least **0.7109**, the stricter of the two bars (0.7095 and 0.7109).

## Result of the 960 px run (2026-12-21)

All numbers: val, pipeline path, 20 px floor, one seed per run. The 960 run's files were checked first: all 32 checkpoints say `imgsz 960`, `lr0 0.0001`, `seed 0`, and each stored epoch matches its file name. `best.pt` is the same weights as `epoch26.pt` (CSV epoch 27).

| Model | Own best cutoff | F1 | Precision | Recall | Detections / labeled | F1 at 0.30 |
|---|---|---|---|---|---|---|
| Original, 640 | 0.30 | 0.6995 | 0.718 | 0.682 | 0.95 | 0.6995 |
| Original, 960 (untrained) | 0.30 | 0.6933 | 0.715 | 0.673 | 0.94 | 0.6933 |
| 640 control (`lr0=0.0001`) | 0.25 | 0.7009 | 0.688 | 0.715 | 1.04 | 0.7022 |
| **Targeted, 960 (`lr0=0.0001`)** | 0.25 | **0.6979** | 0.704 | 0.692 | 0.98 | 0.6969 |

- **Adoption rule: not met.** The bar was 0.7109 and `best.pt` scored 0.6979, short by 0.0130. The best of the last five epochs (0.6990) is short by 0.0119. Epoch jitter at 960 is 0.0014 at each checkpoint's own best cutoff (0.0033 at 0.30).
- **Targeted minus original:** -0.0017 [-0.0054, +0.0019] at own best cutoffs; -0.0027 [-0.0063, +0.0009] at 0.30.
- **Targeted minus 640 control:** -0.0030 [-0.0066, +0.0005] at own best cutoffs; -0.0053 [-0.0089, -0.0019] at 0.30.
- **Image size alone hurts the untrained model:** original at 960 minus original at 640 is -0.0062 [-0.0101, -0.0026]. Training at 960 gives back +0.0046 [+0.0013, +0.0076] over the untrained 960 model, which only returns it to about the 640 level.
- **Small craters:** recall for labeled craters of 20 to 40 px, each at its own best cutoff, is 0.672 (original), 0.704 (640 control) and 0.677 (960). The 960 run does not find more small craters. The control's higher number comes with its lower cutoff, which finds more of everything and costs precision (0.688 against 0.718). At the fixed 0.30 the order is 0.672, 0.667 and 0.638. The cutoff is a precision/recall tradeoff, not an improvement in the model.
- **Speed** (the project owner's Mac, CPU, 100 val tiles): 0.091 s per tile at 640, 0.168 s at 960, 1.84 times as long.
- **Limits:** one seed per run, and seed noise at this learning rate is unmeasured. The data show no gain from 960, not that 960 is worse.

Conclusion: the planned runs are used up (the cap is reached). The original model at 640 and cutoff 0.30 stays. The 640 control is level with the original (+0.0014, interval includes 0), so there is no new model to take to the final test comparison, and **test stays sealed**.

## Success criteria and guardrails

- **All scoring** goes through `collect_detections.py` and `bootstrap_compare.py` with `--min-size 20`, on the pipeline path. Never `model.val()`.
- **Primary:** val F1 at **each model's own best cutoff**, by the rule above. A model's best cutoff is the one that maximizes val F1; if several are within 0.002, take the one whose detections-per-labeled ratio is closest to 1.
- **Reported next to it:** val F1 at the fixed cutoff 0.30.
- **Guardrails ("without hurting other cases"):** detections-per-labeled ratio stays between 0.9 and 1.1; no size or terrain group's recall or precision gets worse by more than its rough margin; duplicates stay near zero.
- **Final:** one run of the old model and one of the chosen new model on test, with `--final`. Report both at their own val-chosen cutoffs and at 0.30.

## Risks, stated up front

- **The control is "more epochs on seen data."** The model already trained on this exact train split for 60 epochs, so more training on it should give **little or no gain**. A flat result is the expected outcome, and the targeted run only counts as better if it beats it by the rule above.
- **A control that gets worse.** This happened at `lr0=0.001` (Control A). It can happen again at `lr0=0.0001`, and that would be a real result.
- **Train/serve skew.** Ultralytics selects checkpoints on the padded path and the pipeline serves unpadded input (see above). A new model may look better in its own logs and not in the pipeline.
- **Beating the control is a low bar.** The control may itself be worse than the original model. The final test comparison is against the original.
- **The val labels omit small craters.** Training treats an unlabeled crater as "not a crater", so fine-tuning on these labels can teach the model to ignore small ones. Decision C addresses the scoring side of this; it does not change what the model learns.
- **Colab limits.** The free tier is not guaranteed and sessions can disconnect. Checkpoints are saved every epoch.
- **Val gets "used up".** Every decision made on val makes it a slightly less independent judge. The cap on runs limits this.

## Steps in order

1. Decision C: write the rule and its tests, and measure the two scorings (with and without the floor) on val. No training.
2. Add `--weights` and `--imgsz` options to `collect_detections.py` and the detector.
3. Set up Colab: dataset download, Secrets token, the explicit optimizer, seeds. (Done: `notebooks/finetune.ipynb`.)
4. First recipe: Control A finished and was scored. Retired (see Decision B).
5. New recipe, `lr0=0.0001`: the control (seed 0, 640), then the targeted run (seed 0, 960). Evaluate the last 5 checkpoints of each for epoch jitter.
6. Compare on val by the rule above, with guardrails and by-size and by-terrain tables.
7. Model versioning: record the model and cutoff with every saved result. (Done 2026-12-22: `model.json`, the `model_id` column, workers refuse a wrong weights file.)
8. CI check that fails if a model scores below the recorded baseline. (Done differently, 2026-12-22: CI has no weights or val images, so it runs the gate's rule and the real bootstrap on committed per-tile counts from the real runs. Scoring real weights is `scripts/gate_model.py`, run on the Mac. **Future work:** `--verify-live`, which re-scores the live model and fails if val F1 drifts from `model.json`.)
9. ~~One final comparison on test.~~ Not run: no candidate beat the original, so there is nothing to compare. Test stays sealed.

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
| 2026-12-18 | Comparisons use the pipeline's predict path (640, no padding) through `collect_detections.py`, not `model.val()`. Finding, logged as train/serve skew: Ultralytics validation pads tiles to 672 px; the pipeline does not. `val()` gives about 6,000 more boxes per model, and the original-versus-Control-A F1 gap is -0.049 on the pipeline path and -0.012 on the `val()` path. Details in the plan. | val |
| 2026-12-18 | **Recipe fix: `lr0` 0.001 to 0.0001, everything else the same** (AdamW, 30 epochs, patience 10, `warmup_bias_lr=0.0`). Reason: the `lr0=0.001` recipe was unstable. Control A's val mAP50 swung from 0.555 to 0.765 between epochs and peaked at epoch 6; Control B (not verified from files) reported the same by the project owner. A fix to a broken recipe, not a sweep. | Control A's per-epoch val curve, after seeing its val F1 below the original's |
| 2026-12-18 | Runs now: one new control (seed 0, 640) and one targeted (seed 0, 960), both at `lr0=0.0001`, in folders suffixed `_lr0.0001`. The second control seed is dropped, so seed noise is unmeasured. This replaces the "second control seed" and "`lr0=0.001` for all runs" entries above. Control A at `lr0=0.001` is kept as a record. | planning |
| 2026-12-21 | Measured epoch jitter for the new control (`lr0=0.0001`, 640): 0.0013 in F1 over its last 5 epochs (0.0007 at the fixed cutoff 0.30). Seed noise at this learning rate is unmeasured. The new control scored level with the original (F1 0.7009 against 0.6995; bootstrap interval for the difference -0.0012 to +0.0040). | val |
| 2026-12-21 | **Adoption rule:** switch to 960 px only if its val F1 beats both the original and the 640 control by at least 0.01 (2.25 times the pixels per tile). A smaller gain is reported, not adopted. Set before the targeted run's result was seen. | planning |
| 2026-12-21 | **Result: 960 px not adopted.** Targeted 960 `best.pt` val F1 0.6979 against the bar of 0.7109 (original 0.6995, 640 control 0.7009). Applied as written. Original at 960 untrained scored 0.6933; recall for 20 to 40 px craters did not improve. 960 costs 1.84 times the time per tile. | val |
| 2026-12-21 | **Fine-tuning is closed.** Keep the original model at 640 px and cutoff 0.30. Experiment cap reached. Test stays sealed; no old-versus-new test comparison is run because no candidate beat the original. The cutoff differences between models are a precision/recall tradeoff, not a model improvement. | val |
| 2026-12-22 | **Model versioning.** `model.json` is the single record of the live model: source, pinned commit, weights SHA-256, image size, cutoff and val scores. Results carry `model_id` = weights hash, image size and cutoff, in a nullable column written in the same UPDATE that marks the tile done; old rows stay NULL, not guessed. Workers check the hash before claiming; `merge_region.py` refuses mixed model ids. | planning |
| 2026-12-22 | **Eval gate** (`model_gate.py`, `scripts/gate_model.py`): pass only if F1 beats the live model by at least 0.01, the 95% paired-bootstrap interval is entirely above 0, and detections per labeled crater are within 0.9 to 1.1. Each side at its own best cutoff, 20 px floor, val only. The `lr0=0.001` run and the 960 run are rejected by it ("no gain"). Per-size and per-terrain guardrails are not checked, because the fixtures hold per-tile counts only. | val |
