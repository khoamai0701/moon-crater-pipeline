# AWS plan

Status: **planned (2026-12-22). No machines or storage exist on AWS yet.** Goal: run the pipeline on several real machines, prove that it survives losing one, then process the whole Moon between 45°S and 45°N.

## Decisions (2026-12-22)

- **Region: `us-east-2` (Ohio).** Everything goes there, S3 included, so tiles move between S3 and the machines without a transfer charge.
- **Never upgrade to the paid plan.** If something needs it, we do without. Joining AWS Organizations or setting up Control Tower [upgrades the account automatically](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), so we do neither.
- **Stop at $25 spent.** Budget alerts at $10 and $25.
- **Workers wait** while another worker's tile is unfinished, instead of quitting.
- **A failed download gets 3 tries**, with a short pause between them. This is separate from the 3 claims a tile gets.
- **Correct tiles for latitude, but build it only at step 4.** Steps 1 to 3 use tiles that already exist.
- **On-demand machines only.** We could not confirm that the Free plan allows spot.
- No Kubernetes, no Terraform.

## Limits

| Limit | Status |
|---|---|
| Free-tier machine types include `t3.small`, `t4g.small`, `c7i-flex.large`, `m7i-flex.large` | [AWS docs](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) |
| Default of 5 vCPUs running at once per region; each machine planned here has 2 | [AWS docs](https://docs.aws.amazon.com/ec2/latest/instancetypes/ec2-instance-quotas.html) |
| The plan ends after 6 months or when credits run out; data is deleted after 90 more days | [AWS docs](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) |
| This account's limit in `us-east-2` is **16 vCPUs** | Checked by the owner in Service Quotas |
| Whether the Free plan restricts S3, ECR or Session Manager | **Not confirmed** |

## Setup

- **S3** holds tiles and database backups. Public access is blocked.
- **ECR** holds the worker image, built for Intel (`linux/amd64`).
- **Firewall:** no inbound access from the internet. Only worker machines can reach Postgres, on port 5432.
- **Terminal access** is through Session Manager: no open ports, no SSH keys.
- **No stored keys.** Machines get temporary credentials from an IAM role. The database password is new, and is kept in Parameter Store, never in the repo or image.
- Machines have public addresses for outgoing downloads, which avoids a paid NAT gateway.

### Which machines

One `t3.small` for Postgres and up to four `c7i-flex.large` workers: 10 vCPUs, within the limit of 16. If 4 GB of memory is too little for a worker, use `m7i-flex.large` (8 GB).

Step 1 uses a single `c7i-flex.large` that runs both Postgres and one worker.

## Steps

Costs are estimates from the `us-east-2` prices in AWS's public price list (2026-12-22): `t3.small` $0.0208 an hour, `c7i-flex.large` $0.0848, `m7i-flex.large` $0.0958, `gp3` disk $0.08 per GB-month. A public address adds $0.005 an hour per machine. The hours are guesses until step 1 measures the speed on Intel.

| Step | What | Pass when | Cost |
|---|---|---|---|
| 0 | Budget alerts, code changes | Local tests pass | under $1 |
| 1 | One machine running Postgres and one worker, the existing 64 region tiles | 64 done, 2,046 raw, 632 merged, boxes within 0.01 px of the local result | under $1 |
| 2 | Add worker machines, the 450 test tiles | Every tile done exactly once; speed recorded for each number of workers | about $1 |
| 3 | Terminate a worker machine mid-tile (never the one with Postgres) | Its tile finishes on attempt 2; nothing left `processing` | under $1 |
| 4 | One high-latitude strip, then all of ±45° | All done, failures explained, backup in S3 | $1 to $4 |

The largest setup (Postgres and four workers) costs about $0.40 an hour, or $9.50 a day if forgotten.

## Checked locally (2026-12-22)

- The normal image build on the Mac is ARM-only. A temporary Intel build ran under emulation.
- The Mac, the ARM image and the Intel image all gave 2,046 raw and 632 merged on the 64 tiles. Boxes differed by at most 0.0001 px. Speed on real Intel hardware is not measured.

## Code changes

For steps 1 to 3:

1. Workers wait while another worker's tile is unfinished.
2. Workers read tiles from S3, with 3 tries.
3. Pinned package versions.
4. An Intel image.

Left for step 4:

- **Latitude correction.** The model was trained on tiles where craters stay round. On the flat map they are stretched sideways by 1/cos(latitude), 1.41 times at 45°. The region so far is on the equator, where this does not show.
- Cutting, enqueueing and merging the whole band; today they are tied to one square region. Merging must handle the map's left and right edges meeting.
- **Tile count:** 342 × 85 = 29,070 at stride 320 on the flat map, about 26,200 with latitude correction.
- **Source image:** the 6 GB USGS 100 m mosaic, cut on EC2. The current region came from NASA Trek, so compare the two sources on that region first.

## Settings to remember on the machines

- `TILES_BUCKET` is the bucket's name, `AWS_DEFAULT_REGION` is `us-east-2`, and `DATABASE_URL` comes from Parameter Store.
- The machine's role needs `s3:ListBucket` on the bucket (the worker checks access before claiming anything) and `s3:GetObject` on its files.
- Set the metadata "hop limit" to 2 on each machine. With 1, a program inside a Docker container cannot reach the machine's temporary credentials.
- Tiles keep their database path as their S3 key: `regions/region_0N_295E/...` and `images/test/...`.

## Shutting down

- **After each session:** back up Postgres to S3, terminate worker-only machines, stop the Postgres machine. A stopped machine still pays for its disk.
- **At the end:** download the results, then delete machines, disks, snapshots, the S3 bucket, ECR images, the stored password and any reserved IP addresses. Check Billing over the next two days.
- Budget alerts [update only every 8 to 12 hours](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) and do not stop anything, so shutting down is manual.
