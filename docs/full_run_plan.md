# Step 4 plan: the whole Moon, 45° S to 45° N

Status (2026-12-29): **the whole Trek map is downloaded and cut into 26,166 tiles, and every check passed (end of part 4).** The 45° strip test failed two checks by its original limits. Both limits were changed afterwards, see part 6. **The AWS run is done (2026-12-30): 26,166 tiles, none failed. Its results passed every limit in part 6: 248,660 crater detections of 2 km and up.**

Plan agreed on 2026-12-23, before any USGS image was downloaded or compared. The limits in part 2 were not changed afterwards.

**USGS failed the comparison (2026-12-23), so the full run uses NASA Trek images.** Results are at the end of part 2.

Times and sizes are estimates unless marked as measured.

## Next time

1. **A small backup script:** `scripts/backup_loop.py`, a loop on the database machine. Every 5 minutes it backs up, uploads to S3, and deletes the local copy only after the upload worked. A failure prints a loud error and the loop goes on. Once every tile is finished, it makes one final backup and stops. Used in the real run: 8 backups, none failed.
2. **Upload the tiles to S3: done and checked on 2026-12-30.** `scripts/check_s3.py` runs once more before any worker starts.
3. **The real run: done on 2026-12-30.** One full run, with no separate strip run first. The first 494 tiles matched the Mac, see the end of part 6. Results and commands are in `docs/aws_plan.md`, step 4.
4. **Remove the duplicates and check the limits: done on 2026-12-30.** Everything passed, with weak spots, see the end of part 6.
5. **Next:** review the sheet of 79 places where the owner had no matching box, then make the crater list and maps in part 7.

## Decisions

- The four limits in part 2 are fixed.
- If USGS fails, use NASA Trek images for the whole band. **It failed, so we use Trek.**
- The headline total counts only craters of 2 km and up (20 px). Smaller ones are saved too, marked unreliable. Decided after the comparison, because of what it showed about small craters.
- Cut the tiles on the Mac, not on EC2.
- Back up the database every 5 minutes during the run.
- The full crater list goes in a GitHub Release. Only a small web copy goes in the repo.
- Khoa writes the latitude function.

## 1. Download size and disk space

The USGS file is 5,959,263,751 bytes. That is about one byte per pixel for 109,164 x 54,582 pixels, so it is probably uncompressed, with one row after another. If the start of the file confirms it, we fetch only the rows we need.

| For | Download |
|---|---|
| The existing region | 0.32 GB (done) |
| Three strips near 45° | not needed: USGS failed |
| The whole band | not needed: USGS failed |

With Trek instead: about 2.1 GB to download (see the end of part 2) and 5.7 GB of tiles (both measured). The Mac had 114 GB free on 2026-12-23.

## 2. USGS compared with NASA Trek

The model was trained on NASA Trek images. The question is whether it works as well on USGS images.

**Setup.** The region is `region_0N_295E` (2880 x 2880 px at 100 m/px). The USGS version covers the same area, is resized the same way (Lanczos), and is cut into the same 64 tiles. Both use the live model, 640 px, confidence 0.30, and the same ownership rule. The Trek side must first reproduce the known 632 merged detections; if it does not, the comparison itself is broken and we stop.

**Normal wobble.** The Trek region is shifted by half a pixel in x and y (bicubic), saved again, and run through the same steps. Its boxes are shifted back before matching.

**Matching.** One to one with `match_detections` at IoU 0.5. The share is 2 x matches / (detections in A + detections in B).

| Check | Measured as | Fails if |
|---|---|---|
| 1. Position | Shift between the two images by phase correlation: over the whole region, and the median over a 5 x 5 grid of patches | either is more than 1.0 px |
| 2. Count | Merged USGS detections, against 632 | below 600 or above 664 |
| 3. Same craters | Share matched, Trek against USGS, compared with Trek against shifted Trek | more than 5.0 points lower |
| 4. Accuracy | F1 on the 450 validation tiles, cut again from USGS | USGS F1 is lower by 0.01 or more |

- Checks 1 to 3 need only the region. Check 4 needs the whole band, so it runs only if the first three pass.
- Check 4 uses confidence 0.30, IoU 0.5 and the 20 px size floor, as in the model gate. The USGS tiles are saved as JPEG at quality 92, like the dataset.
- Check 4 also shows the 95% paired bootstrap interval of the F1 difference (1,000 resamples of tiles, seed 0). The interval is for information: the 0.01 limit decides.
- Reported but not a reason to fail: brightness and contrast differences, and the worst patch shift.
- The test tiles stay sealed.

### Results (2026-12-23): USGS failed

Checks 2 and 3 failed. Check 4 (F1) was not run, because it needs the first three to pass.

| Check | Result | Limit | Verdict |
|---|---|---|---|
| 1. Position | 0.37 px whole region, 0.36 px patch median (worst patch 0.62) | 1.0 px | pass |
| 2. Count | **976** against 632, +54.4% | 600 to 664 | **fail** |
| 3. Same craters | 74.4%, against 81.9% for the normal wobble: **7.5 points lower** | 5.0 points | **fail** |

Trek reproduced its known 632.

**One change to the method, made after the first run.** Phase correlation read 0.98 px for a known shift of 0.71 px, so the script stopped before giving any verdict. Position is now measured with ECC alignment, which reads that shift as 0.707 px. The limits did not change, and USGS was under 1 px with both tools. Checks 2 and 3 do not use the position tool.

**Why the counts differ.** The USGS image is sharper, and the model reacts strongly to that in small craters:

| Size | Trek | Trek, shifted half a pixel | USGS |
|---|---|---|---|
| 2 km and up | 364 | 350 | 352 |
| Under 2 km | 268 | 105 | 624 |

- The half-pixel shift also blurs the image slightly. In one-off tests, a slight blur without a shift gave 405 detections, and a whole-pixel shift without blur gave 622. So sharpness matters here, not position.
- At 2 km and up the sources nearly agree. This split was made after seeing the failure, so it explains the result but does not overturn it.
- Counts under 2 km are fragile with either source, and the training labels are incomplete there.

To repeat: `scripts/compare_sources.py`.

### Trek download plan (done)

**Strips: done and checked.** All 4,608 pieces arrived on 2026-12-23, after many dropped connections and retries. The check, repeated on 2026-12-28, found nothing missing, extra or broken.

**The rest: done and checked on 2026-12-28.** 61,952 pieces in about 5 hours 50 minutes, none failed. All 66,560 pieces are there, none broken, blank or identical, and `region_0N_295E` rebuilt from them equals the old image pixel for pixel.

**The sunlight flips at 180° and at 90° W.** The check's worst edges are there. The pieces are the right ones: four of them, fetched again, equal the server's copies. The map itself changes lighting direction. At 90° W one large crater continues across the line, but each half is lit from the opposite side. The model may find such craters harder, so the test near 45° reports 180° and 90° W separately from ordinary areas.

**Usage rules.** Checked on 2026-12-23:
- Trek's About page and its tile API page give no speed limit, bulk rule or terms of use, and there is no `robots.txt`. The API page explains how to request tiles directly, without a map program, so scripts are an expected use.
- NASA's media page says its images are generally not copyrighted and asks for NASA to be credited as the source. Credit: NASA/GSFC/Arizona State University, retrieved from NASA Trek.
- No published limit is not permission to go fast, so we set our own.

**What to get.** Zoom 8, the same level as the training tiles: 256 x 256 px JPEGs. Eight samples averaged about 32 KB and 0.34 s each.

| Part | Trek rows | Pieces | Size | Time at 3 per second |
|---|---|---|---|---|
| 45° test strips | 63 to 67 and 189 to 192 | 4,608 | about 0.15 GB | about 26 min |
| The rest | 68 to 188 | 61,952 | about 2.0 GB | about 5.7 hours |
| Total | 63 to 192 | 66,560 | about 2.1 GB | about 6.2 hours |

**Polite speed.** One connection, at most 3 requests per second, with a generic program name and no personal details. Run the long part overnight, with the Mac kept awake.

**Retries.**
- A timeout, dropped connection or server error (5xx): try 3 more times, after 5 s, 30 s and 2 min.
- "Too many requests" (429) or "busy" (503): wait as long as the server asks, or 5 min if it does not say, and halve the speed for the rest of the run.
- "Not allowed" (403): stop at once. Do not work around it.
- "Not found" (404): record it as missing. Never fill it with black. Trek's documentation says a missing tile means no data, and this map should have none.
- Ten failed pieces in a row: stop the run.
- No internet on the Mac (the server's name can't be looked up): wait up to 4 hours for it. Nothing reaches Trek meanwhile, so this does not use up tries.

**Resuming.** Each piece is written to a temporary name, checked, then renamed. So a file with its final name is always complete. Starting again skips pieces that exist, and a list (`manifest.jsonl`) records each piece's size and sha256.

**Strips first.** `download_trek.py strips` gets only the strips. `download_trek.py rest` gets everything else. Khoa approved it on 2026-12-28, after the strip test and the changed limits in part 6.

**Where the files live:** `~/moon-data`, outside the project. The project is in a folder that iCloud syncs. `map_data.py` sets the place, and `MOON_DATA` can change it.

**Nothing missing or broken.** Each piece is checked as it arrives: size as announced by the server, a real JPEG that decodes fully, 256 x 256 px, grayscale. A separate `check` command then reads the disk again:
1. Every expected row and column is there, exactly 4,608 for the strips or 66,560 in total, with no extras.
2. Every file still decodes and matches its sha256.
3. All-black, single-color and identical pieces are listed, to be looked at.
4. Neighboring pieces continue across their shared edge. The worst edges are listed, to be looked at. This catches a piece saved in the wrong place.
5. After the full download: rebuild `region_0N_295E` from the pieces. It must equal the existing image pixel for pixel.

## 3. The latitude correction

Every row of the flat map is equally wide, but real circles around the Moon shrink away from the equator. The map stretches craters sideways by 1 / cos(latitude), which is 1.41 at 45°.

Fix: cut a wider piece and squeeze it to 640 px. The height does not change.

    width to cut = 640 / cos(latitude)

This is in pixels of 100 m. Trek's pixels are about 83 m at the equator, so the cutting code multiplies both width and height by 1.2007 to get Trek pixels. The function itself (`source_width` in `latitude.py`) does not need to know that.

Checks:
- 0° gives 640, 60° gives 1280, and +45° and -45° give the same width.
- A point converted from map to tile and back lands in the same place.
- Near 45°, detected boxes are about as wide as they are tall. Without the fix they would be about 1.4 times wider.

One correction per tile is off by about 1% at the edge of the owned area in the northernmost tiles.

## 4. Which tile owns which area

- **Rows:** 85, spaced 320 px (about 1.06°). The top and bottom rows own slightly more, to reach exactly 45°.
- **Column 0** is centered on the 180° line, so a crater on the line is well inside one tile's own area.
- **In a row:** tiles are spaced evenly around the Moon, 342 at the equator and 245 in the top row. Total: **26,166 tiles**.
- **Ownership:** each tile owns an equal slice of longitude around its center. Only the tile that owns a detection's center keeps it.
- **Where the map's edges meet (180°):** the last tile's neighbor is the first tile. A tile across the edge joins the right end of the map to the left end.

Checks: a million random points each have exactly one owner, and a tile across the edge matches one cut from a shifted copy of the map.

### Results (2026-12-29): all tiles cut, every check passed

`scripts/cut_band.py full` cut the tiles into `~/moon-data/full_tiles` in about a minute and a half. It is safe to stop and run again: a tile gets its final name only when it is complete. `scripts/check_tiles.py` then read every tile again:

| Check | Result |
|---|---|
| Tiles there, and open at 640 x 640 | 26,166 of 26,166 |
| Missing, blank, identical or unfinished tiles, or " 2" copies | 0 |
| Equal to the tiles of the 45° strip test, pixel for pixel | 739 of 739 |
| Tiles across 180°, against the same tiles cut from a turned map | 255, all identical |
| Neighbors line up beside 180° (limit 0.5 px) | worst 0.068 px |
| Neighbors line up everywhere else (limit 0.5 px) | worst 0.050 px |
| Total size | 5.67 GB |

**Known limitation: craters right on the 180° and 90° W lines.** The sunlight changes sides there, so the two halves of a small crater on the line are lit from opposite sides. It can look like two shadows side by side, and the model may miss it or count it twice. The tiles are not wrong: in one tile, two such pairs were compared with the Robbins catalog, and each is a single 3 km crater. We do not correct for this. Part 6 scores both lines separately.

## 5. Backups and restore test

- The database machine saves a compressed `pg_dump` to S3 every 5 minutes, each with its own name, while the workers keep running.
- If that machine dies: start a new one, load the newest backup, lose about 5 minutes of work.
- **Restore test on the Mac:** stop a small run halfway, load its backup into a new database, let the workers finish. The totals must match an uninterrupted run. During the real run, load one backup on the Mac too.
- **Long-list test:** each claim searches the tile list, which becomes 58 times longer. Try 26,166 fake rows on the Mac and add an index if claims are slow.

### Long-list test (2026-12-29): failed, then passed with two indexes

Four workers, results of a real size, no model: a 243 ms pause stands in for it. The limits were set before the first run and did not change. To repeat: `scripts/long_list_test.py`, and `--without-indexes` for the old version. It uses its own temporary database.

| Before each tile: expire + claim | Limit | Start | Middle | End |
|---|---|---|---|---|
| First run, median | 10 ms | **14.2, fail** | **15.7, fail** | **12.7, fail** |
| First run, 95th percentile | 25 ms | 18.4 | 17.7 | 17.3 |
| With the indexes, median | 10 ms | 2.6 | 2.8 | 3.1 |
| With the indexes, 95th percentile | 25 ms | 6.5 | 4.6 | 5.8 |

- **Correct every time:** all 26,166 tiles were claimed and saved exactly once, before and after.
- **Cause:** without an index, every claim read all rows, and sorted all the waiting ones to take one.
- **Fix:** `db/004_queue_indexes.sql` adds two small indexes that list only unfinished tiles. The queries did not change. Claims now use `tiles_open`, with no sort and no full read.
- **Saving a tile** takes 0.1 to 0.4 ms longer, too little to tell from normal variation.
- **Old index entries** of finished tiles add about 0.1 ms by the end. While a long read such as a backup is open they can't be cleared: 0.9 ms per claim after 100 tiles, 4.4 ms after 13,000. It recovers soon after the read ends.
- **Add rows in batches.** Adding all 26,166 in one go lost the connection in 20 of 36 tries through Docker on the Mac. Batches of 1,000 worked 36 of 36 times.
- These times are from the Mac. The database machine on AWS may be slower.

### Restore test (2026-12-29): passed

The real worker and model on the 64 region tiles, two workers, in temporary databases on the Mac. The pass list was written down before the run. To repeat: `scripts/restore_test.py`, about 6 minutes.

A backup was taken while both workers were busy. Then the workers were killed and the database was deleted, with 44 tiles done. A new database was loaded from the backup, and new workers finished the run.

| Check | Result |
|---|---|
| All tiles finished, none failed | 64 of 64 |
| Exactly the detections of an uninterrupted run | 64 of 64 |
| Merged total | 632, as known |
| Tiles done in the backup, not done again | 34 of 34 |
| Tiles in progress in the backup | 2, both taken over 300.0 s after their first claim and finished on the second try |
| Both queue indexes in the restored database | yes |

- **What a crash costs:** the work since the last backup (here 10 tiles, done again), plus up to 5 minutes until tiles that were in progress can be taken over.
- **Filling the queue again is safe.** Killed after 8 of 27 batches and run again, it gave exactly 26,166 tiles, and finished tiles stay finished (`tests/test_enqueue.py`). But a tile is known only by its `image_path`, so the same tile under another folder name would be added twice.
- **`scripts/enqueue_band.py` fills the queue for the full run.** It always uses the folder name `full_tiles`, adds 1,000 tiles at a time, and refuses a queue that holds other tiles. It checks that the files, and afterwards the queue, are exactly the 26,166 expected names.
- **Backup size, estimated** from the real strip results: about 67 MB for the finished run, 7 to 8 seconds on the Mac.

## 6. Small test near 45°

Three rows, 739 tiles, on the Mac: the two northernmost (245 and 249 tiles) and the southernmost (245). All cross 180°.

**Limits, approved on 2026-12-28 before the test was run.** They must not change after results are seen. The results are not used to change the model or the confidence cutoff.

Only craters of 2 to 30 km count. "Catalog" is Robbins 2018, each crater a square box of its diameter. Matching is one to one at IoU 0.5, confidence 0.30.

| Check | Reference | Fails if | Blocks the full run |
|---|---|---|---|
| Tiles finished | | fewer than 739 | yes |
| Missing or broken map pieces | 0 | any | yes |
| North and south, each: median width / height | 0.998 on validation | outside 0.95 to 1.05 | yes |
| North and south, each: same crater kept by two tiles | 0% in `region_0N_295E` | more than 1% of kept | yes |
| North and south, each: seen by 2+ tiles, kept by none | 1.1% in `region_0N_295E` | more than 2.5% of kept | yes |
| North and south, each: median position error | 0.4 px across, 1.3 px down on validation tiles beyond 35° | more than 2 px either way | yes |
| North and south, each: catalog craters found | 71% on the same tiles | below 66% | yes |
| North and south, each: F1 | 0.72 on the same tiles | below 0.67 | yes |
| 180°: join bug | | any | yes |
| 180°: catalog craters found | all ordinary areas | more than 15 points lower | no: marked unreliable |
| 90° W: catalog craters found | all ordinary areas | more than 15 points lower | no: marked unreliable |

- **Areas:** the 180° and 90° W areas reach 32 km on each side of the line. Everything else is ordinary: north is the two top rows, south is the bottom row.
- **Join bug at 180°**, either of these:
  1. A crater was kept twice, or seen by two or more tiles and kept by none, although all those tiles put its center in the same tile's area. Then exactly one tile should have kept it. If they put the center on different sides of a tile border, that is the ordinary border disagreement, which happens everywhere. Every case at 180° is listed either way.
  2. A tile across the join differs by more than 1 gray level from the same tile cut from a map turned by 90°, where the join is not at the edge.
- **If fewer craters are found at 180° or 90° W but the join is clean**, the area is marked unreliable and the work continues.
- **For information:** the same scores for longitudes the model never trained on.

**Lighting flips in the strips:** checked on 2026-12-28, none found besides 180° and 90° W. The sun is in the east from 180° to 90° W and in the west elsewhere. A patch smaller than about 3° could have been missed.

### Results (2026-12-28): two blocking checks failed

**The test failed, and the full run is blocked until a replacement for the failed limit is approved.** The limits above are as they were committed in `bfdde39`, before the test.

| Check | North | South | Limit | Verdict |
|---|---|---|---|---|
| Tiles finished | 739 of 739 together | | 739 | pass |
| Missing or broken map pieces | 0 together | | 0 | pass |
| Median width / height | 0.998 | 0.998 | 0.95 to 1.05 | pass |
| Kept by two tiles | 0.11% | 0.03% | 1% | pass |
| **Seen by 2+ tiles, kept by none** | **5.04%** | 0.18% | 2.5% | **fail (north)** |
| Median position error, across / down | 0.2 / 0.8 px | 0.1 / 1.4 px | 2 px | pass |
| Catalog craters found | 73.9% | 67.9% | 66% | pass |
| F1 | 0.752 | 0.735 | 0.67 | pass |
| **180°: join bug, by the original rule** | **2 craters** | | 0 | **fail** |
| 180°: craters found, against 71.5% in ordinary areas | 68.8% of 112 together | | 15 points lower | reliable |
| 90° W: craters found | 68.3% of 60 together | | 15 points lower | reliable |

F1 in the longitudes the model never trained on was 0.72 to 0.77. South says little about "kept by none": with one row, most craters are seen by two tiles at most.

**The join rule was changed after seeing the results.** The original rule assumed that the tile that owns a crater always sees it too. For both craters at 180° the right tile was the owner, but its own measurement fell just short: 1.96 km against the 2 km floor, and confidence 0.29 against the 0.30 cutoff. New rule: it is a join bug if two tiles both own the same spot, or if the owner saw the crater well enough to keep it and it was still lost. By the new rule there are 0 join bugs. All 9 tiles across the join equal the same tiles cut from a turned map. The original result stays recorded as a failure.

**The 2.5% limit was replaced after seeing the results.** By the original limit, north fails with 5.04%. The replacement, approved on 2026-12-28 before the rest of the map was downloaded:
1. The owner saw the crater well enough to keep it, but it was lost: **any case fails the run.**
2. The owner saw nothing there, even at 0.05 confidence: every case is listed and looked at. Not an automatic failure.
3. **At most 2% of real catalog craters lost** because no owner kept them, north and south separately.

The strips can't test this fairly, because the cap was chosen after seeing them (0.62% north, 0.08% south). The full run can: that data has not been seen. There, nearly every row has a neighbor above and below, so about 1.2% is expected.

**Why north is 5% when the old region was 1.1%:**
- Both were counted the same way. The strip code gives 1.10% on `region_0N_295E`, the number used as the reference.
- The old region's tiles were cropped from one resized image, so overlapping tiles have identical pixels. The strip tiles are resized one by one, so their pixels differ slightly.
- Test: the north strip cut again as one resized image and cropped into tiles, same model and same count. The check fell from **5.04% to 1.19%**. So separate resizing explains almost all of the difference, and the reference was not a fair one.
- Sharing pixels did not make the results more accurate: F1 0.755 against 0.754. It mostly makes overlapping tiles agree with each other.
- Every lost crater on the strips has a known cause: the owner just missed it (under 0.30 or under 2 km), or the tiles put its center on different sides of a border. None are unexplained.
- Of the real catalog craters, 36 of 5,805 in the north (0.62%) and 3 of 3,883 in the south (0.08%) were lost only because no owner kept them.

**An input mistake, fixed before scoring:** the tile folder held 226 extra copies named like `r00_c000 2.png`, byte for byte equal to the originals. The first model run included them. The script now reads only the 739 exact names, and the model was run again.

### On AWS: one full run, compared while it runs

Decided on 2026-12-30. It replaces the earlier plan of running the strips on AWS first.

- Workers take tiles in the order they were added, so the first 494 are the two northern strip rows (245 and 249 tiles). The Mac results for them exist.
- As soon as those 494 are finished, compare them with the Mac results while the run continues.
- **If they don't match, stop the run:** stop the workers, keep the database and its backups, and find the cause first.
- The check is `scripts/compare_first.py`. It runs on the Mac and only reads. It does not stop the workers itself.

**What counts as a match, approved on 2026-12-30 before the run.** It must not change after results are seen.

| Difference between the Mac and AWS | Allowed |
|---|---|
| Same box | every edge within 0.01 px and the scores within 0.0001 |
| Swapped box: another box for the same crater | overlap (IoU) above 0.7 and scores within 0.0001; each one is listed, at most 10 in total |
| Crater on one side only | only if its score is within 0.0001 of the 0.30 cutoff; each one is listed |
| Anything else, or a tile that failed | no: stop the run |

Where the numbers come from:

- **Step 2** ran 450 tiles on AWS that the Mac had also done. Both found the same 17,886 detections. Scores differed by at most 0.000004, and all edges but one box's by at most 0.001 px.
- **That one box was 0.67 px off.** The model draws several boxes per crater and keeps the best score. Here the best two were 0.4109983 and 0.4109981, and each computer kept a different one. So 0.01 px alone would have stopped a good run.
- **The limit of 10 swaps is a judgment.** The 494 tiles have 7 ties as close as 0.000004. A real fault moves far more: shifting every box by 0.05 px gave 31,149 swaps.
- **Borderline craters:** 8 of the 31,149 Mac detections are within 0.0001 of the cutoff.
- A swap can also change whether a neighboring box is kept. That counts as a fail, so look at the listed crater first.

**Result (2026-12-30): match.** 494 tiles and 31,149 Mac detections: 0 wrong, 0 borderline, 1 swapped. The swap is in `r01_c066`, where the best two boxes for one crater scored 0.389400 and 0.389399. The run continued.

### Scoring the full run

**What a failed limit means, agreed on 2026-12-30 before anything was scored.** The limits were written to block the full run, but the run is already done. So if a blocking limit fails:

- It is recorded plainly as **failed**, and no limit is changed.
- The headline total and the web page **wait** until the cause is known.
- Khoa decides what happens next. The AWS backup is kept unchanged.

**How the limits apply to all 26,166 tiles:**

- The same limits, with the two replacements above. The old 2.5% limit is only shown for information.
- North and south of the equator are scored separately, without the areas at 180° and 90° W.
- Found craters at 180° or 90° W more than 15 points lower: marked unreliable, as before.
- The scoring script is a faster version of `scripts/strip_test.py`. It must first give exactly the old results on the 739 strip tiles. If it does not, stop.

### Results of the full run (2026-12-30): every limit passed

`scripts/score_full.py` gave exactly the old results on the 739 strip tiles first. No limit was changed after seeing these results.

| Limit | North | South | Allowed | Verdict |
|---|---|---|---|---|
| Tiles finished | 26,166 together | | 26,166 | pass |
| Missing or broken map pieces | 0 together | | 0 | pass |
| Median width / height | 0.999 | 0.999 | 0.95 to 1.05 | pass |
| Kept by two tiles | 0.07% | 0.07% | 1% | pass |
| The owner saw it well, but it was lost | 0 together | | 0 | pass |
| Catalog craters lost because no owner kept them | 1.32% | 1.51% | 2% | pass |
| Median position error, across / down | 0.2 / 0.6 px | 0.2 / 0.6 px | 2 px | pass |
| Catalog craters found | 72.6% of 123,040 | 70.6% of 148,546 | 66% | pass |
| F1 | 0.757 | 0.746 | 0.67 | pass |
| 180°: join bugs; tiles equal to a turned map | 0; 255 of 255 together | | 0 bugs | pass |
| 180°: found, against 71.5% in ordinary areas | 69.4% of 2,592 together | | 15 points lower | reliable |
| 90° W: found | 58.5% of 1,185 together | | 15 points lower | reliable, but close: 13.0 lower |

**Headline total: 248,660 crater detections of 2 km and up.** Another 137,397 smaller ones are saved, marked unreliable. They are detections, not confirmed craters: about 79% of those from 2 to 30 km match a catalog crater.

Longitudes the model never trained on:

| Longitudes | Catalog craters found | F1 |
|---|---|---|
| 40 to 70° E (validation) | 73.8% | 0.751 |
| 100 to 130° E (test) | 71.2% | 0.758 |
| 110 to 140° W (validation) | 63.8% | 0.708 |
| 50 to 80° W (test) | 64.1% | 0.706 |
| All others | 72.6% | 0.757 |

**Weak spots:**

- **The old 2.5% limit would have failed.** Seen by 2+ tiles but kept by none: 8.71% of kept in the north and 9.51% in the south. That limit was replaced before this run. By the new one, 3,919 catalog craters were lost this way, and the shares are higher than the 1.2% expected.
- **90° W finds 13.0 points fewer craters** than ordinary areas, close to the limit of 15. Say so wherever the map is shown.
- **Two of the four untrained areas are weaker,** both in the west. The cause is not known.
- **In 79 places the owner had no matching box,** even at 0.05 confidence, although another tile found a crater there. This is not a failure by the rule. The script's label "saw nothing" is too strong: in 68 of them the owner had a box that overlaps the other tile's by 0.3 to 0.5, just short of the 0.5 that counts as the same crater. In 11 the overlap was smaller, or there was no box. 34 of the 79 match a catalog crater. All 79 were put on one sheet of pictures for review; a first look showed no pattern that points to a bug.

## 7. Crater list, density maps and web page

Agreed on 2026-12-30, before any density was calculated.

### A. Crater list and density maps

| File | Contents | Where |
|---|---|---|
| Full crater list | 386,057 detections: latitude, longitude, diameter in km, confidence, tile, model id, and whether it is reliable (2 km and up). 248,660 are, 137,397 are not | GitHub Release |
| Density table | one row per 5° square, 1,296 in all | repo |
| Web copy | the 248,660 of 2 km and up, 6 bytes each, about 1.5 MB | repo |
| Run record | image source, model, date, times, cost | `docs/aws_plan.md`, step 4 results |

**Density** is detections per 1,000 km², using each square's true area. A 5° square covers about 22,960 km² at the equator, but only about 16,940 km² at 40 to 45°. All areas together must equal the whole band, about 26,822,000 km². Khoa writes the area function.

**Comparison with the Robbins catalog.** The same squares, the same areas and only 2 to 30 km for both. Three maps: ours, the catalog, and the difference. Density alone can hide misses, because false detections can make up for them. So each square also gets the share of its catalog craters that a detection matches.

**Known before the limits were set:** ordinary areas have about 0.90 detections per catalog crater, and the scores in part 6. The pattern across the squares had not been seen.

**What counts as a bad match, approved on 2026-12-30.** The limits are judgments, and must not change after results are seen.

| Check | Bad match if |
|---|---|
| Rank correlation between the two density maps (1 means the squares are in the same order) | below 0.90 |
| Squares with fewer than 0.60 or more than 1.20 detections per catalog crater, which is a third away from 0.90 | more than 5% of squares |
| Squares where less than half of the catalog craters are found | more than 5% of squares |

- Only squares with at least 50 catalog craters are judged. The others are listed.
- Every bad square is listed. Three or more that touch are looked at, even if the limit passes.
- **If one fails:** it is recorded as failed, no limit changes, the web page waits, and Khoa decides.

**The files must add up to 248,660:**

1. The full list has exactly 248,660 reliable and 137,397 unreliable rows, and no detection twice.
2. The counts in the density table add up to 248,660.
3. The web copy, read back, has the same total and the same count in every square. Positions are rounded down to 0.01° (at most 300 m), which never moves a crater across a 5° line.
4. The page counts what it loaded, and shows an error if the number is wrong.

Two cautions for reading the maps:

- The model was trained on catalog labels from most longitudes, so agreement with the catalog is not independent proof. Show the longitudes it never saw separately.
- Our craters are detections, not confirmed craters.

### B. The web page, first version

One static page on GitHub Pages, fast, and usable on a phone. The replay of the AWS run comes in a second version.

- **Opening view:** the density heat map from 45° S to 45° N over a faint picture of the Moon, with the near side in the middle, a legend with numbers, and the landing sites of Apollo 11, 12, 14, 15, 16 and 17. Their coordinates are checked against NASA's.
- **Tapping a square** shows its density and the share of catalog craters found.
- **"Show craters"** draws circles at true size. Zoomed out it shows only the large ones and says "showing X of 248,660"; more appear when zooming in.
- **On a phone** the map has a fixed height, and you swipe sideways.

**Top of the page:** "A map of 248,660 crater detections, made by running a detection model over NASA images of the Moon from 45°S to 45°N."

**Right below the map, always visible:**

- "These are detections, not confirmed craters. From 2 to 30 km, about 79% match a crater in the published Robbins catalog, and the model misses about 3 in 10 of the catalog's craters. It was trained on labels from that same catalog."
- "Fewer craters are found near 90° W: 58.5% of the catalog's, against 71.5% elsewhere. The sunlight in the images changes direction there. It is not a real gap."

**The 90° W line** gets a dashed line and a striped band, 64 km wide, in both views. The weak strip is much narrower than a 5° square, so the heat map alone would hide it, while the crater view could make it look like a real gap. The numbers stay as measured.

**Sizes, estimated:** page, code and map library 0.1 MB, Moon picture 0.25 MB, density table 0.06 MB. The target is under 0.5 MB before anything appears. The 1.5 MB of craters load only when the button is pressed.

**Tools:** Python makes the files. The page is plain HTML and JavaScript with a copy of Leaflet, a small map library, so there is no build step. It is served from `docs/`. Rejected: a 3D globe, which is heavier, harder to use on a phone, and hides half the Moon.

**If time gets short, cut in this order:** the finer 2° picture, tapping a square, "show craters" (then link to the full list instead). Never cut: the true areas, the limits, the checks that the files add up, the faint Moon picture, the 90° W mark and the notes below the map.

## 8. Time and cost

| Part | Time | Cost |
|---|---|---|
| Compare the sources | done | free |
| Download the Trek strips | done | free |
| Download the rest of Trek | done, 5 h 50 min | free |
| Latitude function, tiles, ownership | writing time | free |
| Restore and long-list tests | about 15 min | free |
| 45° strips on the Mac | about 10 min | free |
| Cut all tiles | done, about 1.5 min | free |
| Upload 5.7 GB of tiles | done, 27 min | about $0.13, plus $0.12 a month |
| AWS: setup, full run, checks, delete | done, 53 min; the run took 28.5 min | about $0.35 |
| Crater list, density and catalog maps | about 20 min | free |
