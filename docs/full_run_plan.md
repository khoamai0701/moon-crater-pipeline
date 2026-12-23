# Step 4 plan: the whole Moon, 45° S to 45° N

Status: **plan agreed on 2026-12-23, before any USGS image was downloaded or compared.** The limits in part 2 were not changed afterwards.

**USGS failed the comparison (2026-12-23), so the full run uses NASA Trek images.** Results are at the end of part 2.

Times and sizes are estimates unless marked as measured.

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
| The existing region | 0.31 GB |
| Three strips near 45° | 0.17 GB |
| The whole band | 3.0 GB |

The tiles add about 5 GB, so about 8 GB in total, or 11 GB with the whole file. The Mac has 114 GB free.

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

## 3. The latitude correction

Every row of the flat map is equally wide, but real circles around the Moon shrink away from the equator. The map stretches craters sideways by 1 / cos(latitude), which is 1.41 at 45°.

Fix: cut a wider piece and squeeze it to 640 px. The height does not change.

    width to cut = 640 / cos(latitude)

Checks:
- 0° gives 640, 60° gives 1280, and +45° and -45° give the same width.
- A point converted from map to tile and back lands in the same place.
- Near 45°, detected boxes are about as wide as they are tall. Without the fix they would be about 1.4 times wider.

One correction per tile is off by about 1% at the edge of the owned area in the northernmost tiles.

## 4. Which tile owns which area

- **Rows:** 85, spaced 320 px (about 1.06°). The top and bottom rows own slightly more, to reach exactly 45°.
- **In a row:** tiles are spaced evenly around the Moon, 342 at the equator and 245 in the top row. Total: **26,166 tiles**.
- **Ownership:** each tile owns an equal slice of longitude around its center. Only the tile that owns a detection's center keeps it.
- **Where the map's edges meet (180°):** the last tile's neighbor is the first tile. A tile across the edge joins the right end of the map to the left end.

Checks: a million random points each have exactly one owner, and a tile across the edge matches one cut from a shifted copy of the map.

## 5. Backups and restore test

- The database machine saves a compressed `pg_dump` to S3 every 5 minutes, each with its own name, while the workers keep running.
- If that machine dies: start a new one, load the newest backup, lose about 5 minutes of work.
- **Restore test on the Mac:** stop a small run halfway, load its backup into a new database, let the workers finish. The totals must match an uninterrupted run. During the real run, load one backup on the Mac too.
- **Long-list test:** each claim searches the tile list, which becomes 58 times longer. Try 26,166 fake rows on the Mac and add an index if claims are slow.

## 6. Small test near 45°

Three rows, about 740 tiles, on the Mac: the two northernmost and the southernmost. All cross 180°. It passes if:
- every tile is done
- boxes are about as wide as tall
- there are no duplicates or gaps at row borders or at 180°
- positions match craters in the Robbins catalog (a 93 MB download)

The same strips then run first on AWS. The full run starts only if the results match.

## 7. What to save

- **Crater list:** latitude, longitude, diameter in km, confidence, tile, model id, and whether the size is reliable (2 km and up).
- **Headline total:** only craters of 2 km and up.
- **Density table:** detections per 1,000 km² in 5° squares, using each square's true area. 2° squares only for the picture.
- **Run record:** image source, model, date, times, cost.
- **Web copy:** a compact crater list of a few MB that GitHub Pages can serve.

**Comparison with the Robbins catalog, after the full run.** Make the same 5° density map from the catalog, with the same area and the same 2 to 30 km sizes. Show three maps: ours, the catalog, and the difference. Density alone can hide misses, because false detections can make up for them. So also show, per square, the share of catalog craters that a detection matches. That share shows where the model misses more.

Two cautions for reading it:
- The model was trained on catalog labels from most longitudes, so it may look better there than in the bands it never saw. Show the test longitudes separately.
- Our craters are detections, not confirmed craters.

## 8. Time and cost

| Part | Time | Cost |
|---|---|---|
| Compare the sources | about 30 min, mostly downloading | free |
| Latitude function, tiles, ownership | writing time | free |
| Restore and long-list tests | about 15 min | free |
| 45° strips on the Mac | about 10 min | free |
| Cut all tiles and upload 5 GB | 30 to 60 min | about $0.13, plus $0.12 a month |
| AWS: setup, strips, full run, checks, delete | 1 to 1.5 hours; the run is about 27 min | $0.40 to $0.60 |
| Crater list, density and catalog maps | about 20 min | free |
