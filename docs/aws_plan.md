# AWS plan

Status: **steps 1, 2 and 3 passed (2026-12-23), step 4 is next.** No machine is running and the firewall has no open port. The bucket, worker image, password and role are kept. Goal: run the pipeline on several real machines, prove that it survives losing one, then process the whole Moon between 45°S and 45°N.

## Decisions (2026-12-22)

- **Region: `us-east-2` (Ohio).** Everything goes there, S3 included, so tiles move between S3 and the machines without a transfer charge.
- **Never upgrade to the paid plan.** If something needs it, we do without. The account uses AWS's [new sign-up](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html): a Builder ID owns it, there is no root user, and AWS already manages an organization behind it. We do not activate advanced AWS features or create an organization ourselves.
- **Stop at $25 spent.** Budget alerts at $5 and $10, to warn long before that.
- **Workers wait** while another worker's tile is unfinished, instead of quitting.
- **A failed download gets 3 tries**, with a short pause between them. This is separate from the 3 claims a tile gets.
- **Correct tiles for latitude, but build it only at step 4.** Steps 1 to 3 use tiles that already exist.
- **On-demand machines only.** AWS's [rules for this kind of account](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.html) deny spot requests.
- No Kubernetes, no Terraform.

## Limits

| Limit | Status |
|---|---|
| Free-tier machine types include `t3.small`, `t4g.small`, `c7i-flex.large`, `m7i-flex.large` | [AWS docs](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) |
| Default of 5 vCPUs running at once per region; each machine planned here has 2 | [AWS docs](https://docs.aws.amazon.com/ec2/latest/instancetypes/ec2-instance-quotas.html) |
| The plan ends after 6 months or when credits run out; data is deleted after 90 more days | [AWS docs](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) |
| This account's limit in `us-east-2` is **16 vCPUs** | Checked by the owner in Service Quotas |
| EC2, S3, ECR, Systems Manager, IAM and Budgets are on the free tier list for this kind of account | [AWS docs](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html) |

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

## Step 1 results (2026-12-23)

**Passed.** One `c7i-flex.large` ran Postgres and one worker on the 64 region tiles.

| | Mac | AWS |
|---|---|---|
| Tiles done | 64 | 64, each on its first claim |
| Raw detections | 2,046 | 2,046 |
| After removing duplicates | 632 | 632 |
| Biggest box difference | | 0.0001 px |

- **Speed:** 63 tiles in 23.2 s from the first claim to the last save, or 0.37 s per tile. That includes loading the model.
- **Memory:** the worker's highest sampled reading was 419 MB, so 4 GB is enough.
- **Step 4 estimate:** about 26,200 tiles at 0.37 s is about 2.7 worker-hours.
- **Cost:** the machine ran for about 17 minutes, roughly $0.03 (an estimate, not from the bill).
- **Backup:** loaded into an empty local database before the machine was deleted: 64 done tiles, 2,046 raw. The machine and its disk were then deleted and checked.

## Step 1 commands

**Status: done on 2026-12-23, results below.** Each has what it does, what it costs and how to undo it. Nothing here opens the machine to the internet or creates a long-lived key.

Expected total: **under $1**. The machine is the only thing billed by the hour, at about **$0.09** ($0.085 machine, $0.005 public address, $0.002 disk).

The commands on the machine were sent with `aws ssm send-command` instead of typed in a session (D2); the lines were otherwise nearly the same.

### Part A: set up the Mac

**A1. Install the AWS command-line tool.**

```sh
curl "https://awscli.amazonaws.com/AWSCLIV2.pkg" -o ~/Downloads/AWSCLIV2.pkg
sudo installer -pkg ~/Downloads/AWSCLIV2.pkg -target /
aws --version    # must be 2.32.0 or newer, because "aws login" needs it
```

- What: lets the Mac send requests to AWS. `sudo` asks for your Mac password.
- Cost: free.
- Undo: `sudo rm /usr/local/bin/aws /usr/local/bin/aws_completer && sudo rm -rf /usr/local/aws-cli`

**A2. Install the Session Manager plugin.**

```sh
curl "https://s3.amazonaws.com/session-manager-downloads/plugin/latest/mac_arm64/session-manager-plugin.pkg" -o ~/Downloads/session-manager-plugin.pkg
sudo installer -pkg ~/Downloads/session-manager-plugin.pkg -target /
sudo ln -s /usr/local/sessionmanagerplugin/bin/session-manager-plugin /usr/local/bin/session-manager-plugin
```

- What: lets `aws` open a terminal on our machine without SSH or an open port.
- Cost: free.
- Undo: `sudo rm -rf /usr/local/sessionmanagerplugin /usr/local/bin/session-manager-plugin`

**A3. Log in with temporary credentials.**

```sh
aws login --profile moon    # if it asks for a region: us-east-2
```

- What: opens the browser, where you sign in with your AWS Builder ID and, if asked, pick your project. The Mac then gets [temporary credentials](https://docs.aws.amazon.com/accounts/latest/reference/sign-in-new.html) that renew themselves for a limited time. The general guide says up to 12 hours; the Builder ID pages do not give a number. After that, run it again. We never create an access key.
- First, turn on two-factor login (MFA) for the Builder ID, in AWS Settings under "Manage security and sign-in". AWS advises registering two devices, because losing all of them means losing the account.
- It worked for the Builder ID owner without adding any permission. If it offers to set up AWS tools for AI coding agents, answer `n`.
- Do not use `aws configure sso`, and do not create an IAM user or access key.
- Cost: free.
- Undo: `aws logout --profile moon`

**A4. Set names used by the later commands.** Run this in every new Mac terminal.

```sh
cd ~/Documents/projects/moon-pipeline
export AWS_PROFILE=moon AWS_REGION=us-east-2
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export BUCKET=moon-craters-$ACCOUNT
export REGISTRY=$ACCOUNT.dkr.ecr.us-east-2.amazonaws.com
export IMAGE=$REGISTRY/moon-worker:step1
echo "$BUCKET"    # should end in your 12-digit account number
```

- What: asks AWS who you are, which also proves the login works, and saves some names. Do not commit or post your account number.
- Cost: free.
- Undo: close the terminal.

### Part B: storage

**B1. Create the bucket.**

```sh
aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint=us-east-2
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
```

- What: makes a private folder in the cloud, and blocks it from ever being made public by accident.
- Cost: an empty bucket is free. Storage is $0.023 per GB-month.
- Undo: `aws s3 rb "s3://$BUCKET" --force` (deletes the bucket **and everything in it**)

**B2. Upload the 64 tiles and the database table files.**

```sh
aws s3 sync data/regions/region_0N_295E "s3://$BUCKET/regions/region_0N_295E" --exclude "*" --include "*.png"
aws s3 sync db "s3://$BUCKET/db" --exclude "*" --include "*.sql"
aws s3 ls "s3://$BUCKET/regions/region_0N_295E/" | wc -l    # should print 64
```

- What: copies about 13 MB from the Mac to S3.
- Cost: under $0.01.
- Undo: `aws s3 rm "s3://$BUCKET/regions" --recursive && aws s3 rm "s3://$BUCKET/db" --recursive`

**B3. Create a private place for the Docker image, and upload it.**

```sh
aws ecr create-repository --repository-name moon-worker
docker buildx build --platform linux/amd64 --load -t moon-pipeline-worker:amd64 .
aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY"
docker tag moon-pipeline-worker:amd64 "$IMAGE"
docker push "$IMAGE"
```

- What: makes a private image store (ECR), rebuilds the Intel image from the current code, logs Docker in with a temporary password, and uploads. The upload is several hundred MB, so it can be slow.
- Cost: $0.10 per GB-month, so about $0.10 a month or less.
- Undo: `aws ecr delete-repository --repository-name moon-worker --force && docker logout "$REGISTRY"`

### Part C: password, permissions and firewall

**C1. Make a new database password.**

```sh
aws ssm put-parameter --name /moon/db-password --type SecureString --value "$(openssl rand -hex 24)"
```

- What: invents a random password and stores it encrypted in AWS, without showing it. It is never in the repo or the image.
- Cost: free.
- Undo: `aws ssm delete-parameter --name /moon/db-password`

**C2. Create the machine's role.**

```sh
aws iam create-role --role-name moon-machine --assume-role-policy-document '{
  "Version": "2012-10-17",
  "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]
}'

aws iam put-role-policy --role-name moon-machine --policy-name moon-access --policy-document '{
  "Version": "2012-10-17",
  "Statement": [
    {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::'"$BUCKET"'"},
    {"Effect": "Allow", "Action": "s3:GetObject", "Resource": "arn:aws:s3:::'"$BUCKET"'/*"},
    {"Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::'"$BUCKET"'/backups/*"},
    {"Effect": "Allow", "Action": "ssm:GetParameter", "Resource": "arn:aws:ssm:us-east-2:'"$ACCOUNT"':parameter/moon/db-password"},
    {"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"},
    {"Effect": "Allow", "Action": ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"], "Resource": "arn:aws:ecr:us-east-2:'"$ACCOUNT"':repository/moon-worker"}
  ]
}'

aws iam attach-role-policy --role-name moon-machine --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name moon-machine
aws iam add-role-to-instance-profile --instance-profile-name moon-machine --role-name moon-machine
```

- What: a role is a permission badge the machine wears, so it needs no stored key. This badge can read our bucket, write only to its `backups/` folder, read the password, download our image, and accept Session Manager terminals. The "instance profile" is the clip that attaches the badge to a machine.
- Cost: free.
- Undo:
  ```sh
  aws iam remove-role-from-instance-profile --instance-profile-name moon-machine --role-name moon-machine
  aws iam delete-instance-profile --instance-profile-name moon-machine
  aws iam detach-role-policy --role-name moon-machine --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
  aws iam delete-role-policy --role-name moon-machine --policy-name moon-access
  aws iam delete-role --role-name moon-machine
  ```

**C3. Create the firewall.**

```sh
export SG=$(aws ec2 create-security-group --group-name moon-machines --description "Moon pipeline: nothing may connect in" --query GroupId --output text)
aws ec2 describe-security-groups --group-ids "$SG" --query "SecurityGroups[0].IpPermissions"    # must print []
```

- What: a new firewall allows nothing in and everything out. `[]` means no way in. We add no rules.
- Cost: free.
- Undo: `aws ec2 delete-security-group --group-name moon-machines` (after the machine is gone)

### Part D: the machine

**D1. Start one machine. Hourly billing starts here.**

```sh
export ID=$(aws ec2 run-instances \
  --image-id resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
  --instance-type c7i-flex.large \
  --iam-instance-profile Name=moon-machine \
  --security-group-ids "$SG" \
  --associate-public-ip-address \
  --metadata-options "HttpEndpoint=enabled,HttpTokens=required,HttpPutResponseHopLimit=2" \
  --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":20,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
  --instance-initiated-shutdown-behavior stop \
  --user-data $'#!/bin/bash\nshutdown -h +240' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=moon-step1}]' \
  --query "Instances[0].InstanceId" --output text)
echo "$ID"
aws ec2 wait instance-status-ok --instance-ids "$ID"
```

- What: rents an Intel machine with 2 vCPUs, 4 GB of memory and a 20 GB disk, wearing our badge and behind our firewall. The last line waits until it is ready.
- **Safety net:** `shutdown -h +240` stops it after 4 hours in case we forget. It works only for the first start, and a stopped machine still pays for its disk.
- Cost: about $0.09 an hour. Stopped: about $1.60 a month for the disk.
- Undo: `aws ec2 terminate-instances --instance-ids "$ID"` (deletes the machine **and its disk**)

**D2. Open a terminal on it.**

```sh
aws ssm start-session --target "$ID"
```

- What: the prompt changes, and what you type now runs on the AWS machine. If it says the target is not connected, wait two minutes and retry.
- Cost: free.
- Undo: type `exit` until you are back on the Mac.

### Part E: on the AWS machine

**E1. Set names and install Docker.** Run the names again in every new session.

```sh
bash
cd ~
export AWS_DEFAULT_REGION=us-east-2
export ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
export BUCKET=moon-craters-$ACCOUNT
export REGISTRY=$ACCOUNT.dkr.ecr.us-east-2.amazonaws.com
export IMAGE=$REGISTRY/moon-worker:step1
export PW=$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)
```

```sh
sudo dnf install -y docker
sudo systemctl enable --now docker
```

- What: the same names as on the Mac, the password read through the badge, and Docker.
- Cost: free, apart from the machine's time.
- Undo: terminating the machine removes everything in this part.

**E2. Start Postgres.**

```sh
aws s3 sync "s3://$BUCKET/db" ~/db
sudo docker network create moon
sudo docker run -d --name db --network moon --restart unless-stopped \
  -p 127.0.0.1:5433:5432 \
  -e POSTGRES_USER=crater -e POSTGRES_PASSWORD="$PW" -e POSTGRES_DB=crater \
  -v pgdata:/var/lib/postgresql/data \
  -v ~/db/schema.sql:/docker-entrypoint-initdb.d/01-schema.sql:ro \
  -v ~/db/002_add_offsets.sql:/docker-entrypoint-initdb.d/02-offsets.sql:ro \
  -v ~/db/003_add_model_id.sql:/docker-entrypoint-initdb.d/03-model-id.sql:ro \
  postgres:17
sleep 15 && sudo docker exec db psql -U crater -d crater -c "SELECT count(*) FROM tiles"    # should print 0
```

- What: the same database as on the Mac, with an empty table. `127.0.0.1` means only this machine can reach it, and the firewall blocks everyone else too.
- Cost: free, apart from the machine's time.
- Undo: `sudo docker rm -f db && sudo docker volume rm pgdata` (deletes this database, not the one on the Mac)

**E3. Fill the queue, from the Mac.** This needs two Mac terminals, with A4 run in both.

Terminal 1, which stays open:

```sh
export ID=$(aws ec2 describe-instances --filters Name=tag:Name,Values=moon-step1 Name=instance-state-name,Values=running --query "Reservations[0].Instances[0].InstanceId" --output text)
aws ssm start-session --target "$ID" --document-name AWS-StartPortForwardingSession --parameters '{"portNumber":["5433"],"localPortNumber":["5434"]}'
```

Terminal 2:

```sh
export AWS_DB="postgresql://crater:$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)@127.0.0.1:5434/crater"
DATABASE_URL="$AWS_DB" .venv/bin/python scripts/enqueue_region.py    # tiles: 64, inserted: 64
```

- What: terminal 1 makes a private tunnel, so port **5434** on the Mac leads to the AWS database. Terminal 2 adds the 64 jobs. Port 5433 is still the Mac's own database. If it says `inserted: 0`, stop: it may have reached the wrong database.
- Cost: free.
- Undo: on the AWS machine, `sudo docker exec db psql -U crater -d crater -c "DELETE FROM tiles"`. Close the tunnel with Ctrl+C.

**E4. Run one tile, then the rest.** On the AWS machine:

```sh
aws ecr get-login-password | sudo docker login --username AWS --password-stdin "$REGISTRY"
run_worker() {
  sudo docker run --rm --name worker --network moon \
    -v hf_cache:/root/.cache/huggingface \
    -e DATABASE_URL="postgresql://crater:$PW@db:5432/crater" \
    -e TILES_BUCKET="$BUCKET" -e AWS_DEFAULT_REGION=us-east-2 \
    "$IMAGE" python scripts/worker.py "$@"
}
run_worker --limit 1
```

If that prints a crater count and not `failed`, run the other 63:

```sh
run_worker
```

- What: downloads our image and processes tiles from S3. One tile first, because a missing permission would otherwise mark all 64 tiles `failed`. To watch memory, run `sudo docker stats` in a second session.
- Cost: free, apart from the machine's time.
- Undo: Ctrl+C stops it. To start over: `sudo docker exec db psql -U crater -d crater -c "UPDATE tiles SET status='pending', attempts=0, result=NULL, model_id=NULL, last_error=NULL, claimed_by=NULL, claimed_at=NULL, finished_at=NULL"`

### Part F: check, back up, shut down

**F1. Compare with the Mac's result.** In Mac terminal 2, with the tunnel open and the Mac's own database running:

```sh
.venv/bin/python - <<'PY'
import os
import psycopg
from merging import to_region_box

SQL = "SELECT image_path, status, result, x_offset, y_offset, claimed_at, finished_at FROM tiles WHERE source_image = 'region_0N_295E' ORDER BY image_path"
local = psycopg.connect("postgresql://crater:crater@127.0.0.1:5433/crater").execute(SQL).fetchall()
aws = psycopg.connect(os.environ["AWS_DB"]).execute(SQL).fetchall()
assert [r[0] for r in local] == [r[0] for r in aws], "different tiles"
assert all(r[1] == "done" for r in aws), "some tiles are not done"

raw = merged = 0
worst = 0.0
for mine, theirs in zip(local, aws):
    assert len(mine[2]) == len(theirs[2]), f"{mine[0]}: {len(mine[2])} craters here, {len(theirs[2])} on AWS"
    for a, b in zip(mine[2], theirs[2]):
        worst = max(worst, *(abs(p - q) for p, q in zip(a["xyxy"], b["xyxy"])))
        raw += 1
        merged += to_region_box(b["xyxy"], theirs[3], theirs[4], 2880) is not None
seconds = sorted((r[6] - r[5]).total_seconds() for r in aws)
print(f"tiles {len(aws)}, raw {raw}, merged {merged}, biggest box difference {worst:.6f} px")
print(f"typical time per tile {seconds[len(seconds) // 2]:.2f} s")
assert (len(aws), raw, merged) == (64, 2046, 632) and worst < 0.01
print("STEP 1 PASSED")
PY
```

- What: only reads from both databases. It passes with 64 tiles, 2,046 raw, 632 merged, and boxes within 0.01 px. The time per tile gives us a real estimate for step 4. We do not use `merge_region.py`, because it would overwrite the pictures in `output/`.
- Cost: free.
- Undo: nothing to undo.

**F2. Back up the database.** On the AWS machine:

```sh
sudo docker exec db pg_dump -U crater -d crater > ~/step1.sql
aws s3 cp ~/step1.sql "s3://$BUCKET/backups/step1.sql"
```

- What: saves the results to S3 before we delete the machine.
- Cost: under $0.01.
- Undo, from the Mac: `aws s3 rm "s3://$BUCKET/backups/step1.sql"`

**F3. Delete the machine. Hourly billing stops here.** On the Mac, in a terminal where `$ID` is set:

```sh
aws ec2 terminate-instances --instance-ids "$ID"
aws ec2 wait instance-terminated --instance-ids "$ID"
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,stopping,stopped --query "Reservations[].Instances[].InstanceId"    # must print []
aws ec2 describe-volumes --query "Volumes[].VolumeId"    # must print []
```

- What: deletes the machine and its disk, then checks that no machine or disk is left in this region.
- Cost: free. What stays (bucket, image, role, firewall, password) costs about $0.10 a month and is reused in step 2.
- Undo: this **cannot be undone**. The backup from F2 is what remains.

**To remove everything instead:** F3, then the undo commands for C3, C2, C1, B3 and B1, then `aws logout --profile moon`.

## Step 2 results (2026-12-23)

**Passed.** One `t3.small` ran Postgres; each worker had its own `c7i-flex.large`. Seconds for 450 tiles, from the first claim to the last save:

| Workers | Run 1 | Run 2 | Run 3 | Average | Speedup |
|---|---|---|---|---|---|
| 1 | 119.59 | 109.63 | 109.05 | 112.8 | 1.0 |
| 2 | 58.21 | 57.03 | 56.04 | 57.1 | 2.0 |
| 4 | 27.33 | 27.25 | 27.19 | 27.3 | 4.1 |

- **Every run:** 450 done, 0 failed, every tile claimed once, 17,886 crater detections, the same fingerprint. Each tile's count also matches the Mac's saved result at 0.30. No run was skipped or repeated.
- **How to read it:** the runs used `bench_worker.py` (below), so loading the model is not included. The machines were not equally fast: with four workers the tiles split about 130, 114, 106 and 101. One machine did all the single-worker runs, which is the likely reason the speedup is slightly above 4.
- **Step 4 estimate:** about 26,200 tiles at the four-worker speed is about 27 minutes.

## Step 3 results (2026-12-23)

**Passed.** Four workers ran the normal `worker.py`. Worker-1 was frozen with `docker pause` while it held a tile, killed with `kill -9` while still frozen, and its machine was deleted without a normal shutdown.

| Tile 118 (`lay_test_0117.jpg`) | Before the kill | At the end |
|---|---|---|
| status | `processing` | `done` |
| claimed_by | `worker-1:1` | `worker-4:1` |
| attempts | 1 | 2 |
| claimed at (UTC) | 23:07:25 | 23:12:28 |
| result saved | no | yes |

- **Takeover:** 5 minutes 3 seconds after the first claim. The lease is 5 minutes and idle workers look every 5 seconds.
- **While it was stuck:** 449 done, 1 `processing`. The three survivors waited, then quit with exit code 0 once all 450 were done.
- **Nothing lost:** 450 done, 449 claimed once and 1 twice, 17,886 crater detections, the same fingerprint as in step 2.
- **One change from the commands below:** `victim.sh` was sent in two parts, freeze and then kill, to read the row in between. The second part checked again that worker-1 still held a tile before killing it.
- **Cost of steps 2 and 3:** the machines ran for about 32 minutes, roughly $0.20 (an estimate, not from the bill).
- **Afterwards:** the backup was test-loaded, then all five machines and their disks were deleted and checked, and the firewall rule was removed.

## Step 2 commands

**Status: done on 2026-12-23, results above.** Goal: the same 450 test tiles with 1, 2 and 4 worker machines, 3 runs each, to see how much faster more machines are.

### How the timing stays fair

One worker needs only about 3 minutes for 450 tiles, so startup time would spoil the numbers.

- **Everyone is ready first.** Each worker downloads the model, loads it and runs one practice tile before it connects to the database. The timing script refuses to start until exactly the expected number of workers are connected.
- **All 450 tiles are released at the same moment.** Until then a "gate" row, which is always `processing`, keeps idle workers waiting instead of quitting.
- **The clock** runs from the first claim to the last save, using the database's own time. Workers look for tiles 5 times a second here, so they start within about 0.2 s of each other.
- **Every run is checked:** 450 done, 0 failed, each tile claimed once, and **17,886 crater detections**. That is the Mac's saved result for these tiles at the 0.30 cutoff. The fingerprint column covers the count of every single tile, so it must be the same in all 9 runs.
- The scripts were tested on the Mac with 16 tiles, 1 and 2 workers and a stand-in for S3.
- Not covered: the runs go 1, 2, 4 in order, and only the first worker machine is used alone. If that machine is unusually fast or slow, the comparison shifts a little.

### Cost

| Item | Per hour |
|---|---|
| 1 `t3.small` for Postgres, with its address and disk | $0.028 |
| 4 `c7i-flex.large` workers, with their addresses and disks | $0.368 |
| **All five** | **about $0.40** |

- The 9 runs take about 15 minutes. With setup and checking, expect **1 to 2 hours, so $0.40 to $0.80**. S3 requests and storage add about $0.01.
- **If everything is forgotten:** all five shut down after 3 hours. The workers delete themselves. The database machine only stops, to protect the results, and then costs about $1.60 a month for its disk. The most the machines can cost is about **$1.20**.
- A `t3.small` pays about $0.05 per vCPU-hour extra if it is kept very busy, so at most about $0.10 an hour more. Our database is mostly idle.
- vCPUs: 2 + 4 × 2 = 10, within the limit of 16.

### If you have to stop halfway

This deletes **all** step 2 machines and their disks, at any point. It needs only a login and this one block:

```sh
export AWS_PROFILE=moon AWS_REGION=us-east-2 AWS_PAGER=""    # if the login expired: aws login --profile moon
aws ec2 describe-instances --filters Name=tag:Project,Values=moon Name=instance-state-name,Values=pending,running,stopping,stopped \
  --query "Reservations[].Instances[].InstanceId" --output text | xargs aws ec2 terminate-instances --instance-ids
```

Then run the proof in H4. Unsaved results are lost, but every run can be repeated. To keep finished runs, do H1 first (under a minute).

**Without the Mac:** on the AWS website, open EC2 in US East (Ohio), choose Instances, select every `moon-` machine, then Instance state, Terminate.

### Part G: prepare

**G1. Set names.** Run A3 and A4 first, then this. Run both again in every new Mac terminal.

```sh
export AWS_PAGER=""
export SG=$(aws ec2 describe-security-groups --group-names moon-machines --query "SecurityGroups[0].GroupId" --output text)
export DB_ID=$(aws ec2 describe-instances --filters Name=tag:Name,Values=moon-db Name=instance-state-name,Values=pending,running --query "Reservations[0].Instances[0].InstanceId" --output text)
WORKERS=($(aws ec2 describe-instances --filters Name=tag:Name,Values=moon-worker Name=instance-state-name,Values=pending,running --query "Reservations[].Instances[].InstanceId" --output text))

# remote FILE MACHINE...  runs a script file on one or more machines and prints the results
remote() {
  local file=$1 cmd id state; shift
  .venv/bin/python -c 'import json,sys; print(json.dumps({"commands": open(sys.argv[1]).read().splitlines()}))' "$file" > "$file.json"
  cmd=$(aws ssm send-command --instance-ids "$@" --document-name AWS-RunShellScript --parameters "file://$file.json" --query Command.CommandId --output text) || return 1
  for id in "$@"; do
    while true; do
      state=$(aws ssm get-command-invocation --command-id "$cmd" --instance-id "$id" --query Status --output text 2>/dev/null)
      case "$state" in Success|Failed|Cancelled|TimedOut) break;; esac
      sleep 2
    done
    echo "=== $id: $state"
    aws ssm get-command-invocation --command-id "$cmd" --instance-id "$id" --query "[StandardOutputContent, StandardErrorContent]" --output text | tail -60
  done
}
```

- What: looks up the firewall and, once they exist, the machines. It also defines `remote`, which sends a script to the machines through Session Manager's Run Command. The machine names are empty until G4 has run.
- Cost: free. Undo: close the terminal.

**G2. Write the three scripts and upload them with the 450 tiles.**

```sh
mkdir -p /tmp/moon-step2
cat > /tmp/moon-step2/bench_worker.py <<'EOF'
"""The normal worker, made ready before it asks for tiles, so timing excludes startup."""
import sys
sys.path.insert(0, "/app/scripts")
import worker

worker.WAIT_SECONDS = 0.2                     # look for new tiles 5 times a second
with worker.open_tile("images/test/lay_test_0000.jpg", None, worker.s3_client()) as tile:
    worker.find_craters(tile, worker.weights_path())   # load the model; saves nothing
sys.argv = ["worker.py"]
worker.main()
EOF
cat > /tmp/moon-step2/setup.sql <<'EOF'
-- Park the 450 tiles, and add a "gate" row. The gate is always 'processing' and its claim
-- never expires, so idle workers wait for more work instead of quitting.
UPDATE tiles SET status = 'failed', last_error = 'parked';
INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px, status, claimed_by, claimed_at)
VALUES ('gate', 0, 0, 100, 'processing', 'gate', 'infinity');
CREATE TABLE bench_runs (
    workers int, run int, seconds numeric, tiles_done int, tiles_failed int, max_attempts int,
    craters int, fingerprint text, tiles_per_worker text,
    PRIMARY KEY (workers, run)
);
EOF
cat > /tmp/moon-step2/bench.sh <<'EOF'
# usage: bench.sh <number of workers>
N=$1; DB=${DB:-crater}
q() { docker exec -i "${CONTAINER:-db}" psql -U crater -d "$DB" -v ON_ERROR_STOP=1 -qAt "$@"; }

# 1. Wait until exactly N workers have loaded the model and connected.
for i in $(seq 240); do
  ready=$(q -c "SELECT count(*) FROM pg_stat_activity WHERE application_name = 'worker' AND datname = '$DB'")
  [ "$ready" = "$N" ] && break; sleep 1
done
[ "$ready" = "$N" ] || { echo "STOP: $ready workers ready, expected $N"; exit 1; }
sleep 2

for run in 1 2 3; do
  # 2. Release all 450 tiles in one go.
  q -c "UPDATE tiles SET status = 'pending', attempts = 0, claimed_by = NULL, claimed_at = NULL,
        result = NULL, model_id = NULL, last_error = NULL, finished_at = NULL WHERE image_path <> 'gate'" || exit 1
  # 3. Wait until none is pending or processing.
  for i in $(seq 600); do
    left=$(q -c "SELECT count(*) FROM tiles WHERE status IN ('pending', 'processing') AND image_path <> 'gate'")
    [ "$left" = 0 ] && break; sleep 1
  done
  [ "$left" = 0 ] || { echo "STOP: $left tiles unfinished after 10 minutes"; exit 1; }
  # 4. Time = first claim to last save, by the database's own clock.
  q <<SQL || exit 1
INSERT INTO bench_runs
SELECT $N, $run, round(extract(epoch FROM max(finished_at) - min(claimed_at)), 2),
       count(*) FILTER (WHERE status = 'done'), count(*) FILTER (WHERE status = 'failed'), max(attempts),
       sum(jsonb_array_length(result)),
       left(md5(string_agg(image_path || ':' || jsonb_array_length(result), ',' ORDER BY image_path)), 8),
       (SELECT string_agg(n::text, ' ' ORDER BY n DESC)
        FROM (SELECT count(*) AS n FROM tiles WHERE image_path <> 'gate' GROUP BY claimed_by) AS split)
FROM tiles WHERE image_path <> 'gate';
SQL
done
docker exec "${CONTAINER:-db}" psql -U crater -d "$DB" -c "SELECT * FROM bench_runs ORDER BY workers, run"
EOF
aws s3 sync /tmp/moon-step2 "s3://$BUCKET/step2" --exclude "*" --include "bench*" --include "setup.sql"

TEST_TILES=$(.venv/bin/python -c "from huggingface_hub import snapshot_download as d; print(d('mvdelibas/ay-krater-lro-wac-robbins-v1', repo_type='dataset', allow_patterns=['images/test/*']))")/images/test
aws s3 sync "$TEST_TILES" "s3://$BUCKET/images/test" --exclude "*" --include "*.jpg"
aws s3 ls "s3://$BUCKET/images/test/" | wc -l    # should print 450
```

- What: `bench_worker.py` is the normal worker, made ready first. `setup.sql` prepares the queue and a results table. `bench.sh` does the 3 timed runs. The tiles are 31 MB.
- Cost: under $0.01.
- Undo: `aws s3 rm "s3://$BUCKET/step2" --recursive && aws s3 rm "s3://$BUCKET/images" --recursive`

**G3. Let our machines reach the database.**

```sh
aws ec2 authorize-security-group-ingress --group-id "$SG" --protocol tcp --port 5432 --source-group "$SG"
aws ec2 describe-security-groups --group-ids "$SG" --query "SecurityGroups[0].IpPermissions[].[FromPort,ToPort,IpRanges,Ipv6Ranges,length(UserIdGroupPairs)]" --output json
```

- What: the firewall's first rule. Port 5432 opens **only to machines behind this same firewall**. The check must show port 5432, two empty lists (`[]` means no internet addresses) and `1` (one group: ours).
- Cost: free.
- Undo: `aws ec2 revoke-security-group-ingress --group-id "$SG" --protocol tcp --port 5432 --source-group "$SG"`

**G4. Start the five machines. Hourly billing starts here, about $0.40 an hour.**

```sh
start() {    # start NAME TYPE COUNT WHEN_SHUT_DOWN
  aws ec2 run-instances --count "$3" --instance-type "$2" \
    --image-id resolve:ssm:/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
    --iam-instance-profile Name=moon-machine --security-group-ids "$SG" --associate-public-ip-address \
    --metadata-options "HttpEndpoint=enabled,HttpTokens=required,HttpPutResponseHopLimit=2" \
    --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":20,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
    --instance-initiated-shutdown-behavior "$4" --user-data $'#!/bin/bash\nshutdown -h +180' \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$1},{Key=Project,Value=moon}]" \
    --query "Instances[].InstanceId" --output text
}
export DB_ID=$(start moon-db t3.small 1 stop)
WORKERS=($(start moon-worker c7i-flex.large 4 terminate))
echo "database: $DB_ID   workers: ${WORKERS[@]}"
aws ec2 wait instance-status-ok --instance-ids "$DB_ID" "${WORKERS[@]}"
aws ssm describe-instance-information --query "InstanceInformationList[].[InstanceId,PingStatus]" --output text    # five lines, all Online
```

- What: one database machine and four workers, set up like the step 1 machine. All start now so that setup happens once.
- Cost: about $0.40 an hour until H3.
- Undo: the "stop halfway" block above.

**G5. Start Postgres on the database machine.**

```sh
cat > /tmp/moon-step2/start-db.sh <<'EOF'
set -e
export AWS_DEFAULT_REGION=us-east-2
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
dnf install -y -q docker > /dev/null && systemctl enable -q --now docker
aws s3 sync "s3://moon-craters-$ACCOUNT/db" /opt/moon/db --only-show-errors
aws s3 sync "s3://moon-craters-$ACCOUNT/step2" /opt/moon/step2 --only-show-errors
export POSTGRES_PASSWORD=$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)
PRIVATE_IP=$(hostname -I | awk '{print $1}')
docker run -d --name db --restart unless-stopped \
  -p 127.0.0.1:5433:5432 -p "$PRIVATE_IP:5432:5432" \
  -e POSTGRES_USER=crater -e POSTGRES_PASSWORD -e POSTGRES_DB=crater \
  -v pgdata:/var/lib/postgresql/data \
  -v /opt/moon/db/schema.sql:/docker-entrypoint-initdb.d/01-schema.sql:ro \
  -v /opt/moon/db/002_add_offsets.sql:/docker-entrypoint-initdb.d/02-offsets.sql:ro \
  -v /opt/moon/db/003_add_model_id.sql:/docker-entrypoint-initdb.d/03-model-id.sql:ro \
  postgres:17 2> /dev/null
for i in $(seq 60); do docker exec db pg_isready -q -h 127.0.0.1 -U crater && break; sleep 1; done
docker exec db psql -U crater -d crater -c "SELECT count(*) FROM tiles"
EOF
remote /tmp/moon-step2/start-db.sh "$DB_ID"    # should end with a count of 0
```

- What: the same as step 1, except that Postgres also listens on the machine's private address, which only our other machines can reach.
- Cost: only machine time. Undo: H3 deletes it.

**G6. Fill the queue, then park the tiles.** Terminal 1, after G1, stays open:

```sh
aws ssm start-session --target "$DB_ID" --document-name AWS-StartPortForwardingSession --parameters '{"portNumber":["5433"],"localPortNumber":["5434"]}'
```

Terminal 2:

```sh
DATABASE_URL="postgresql://crater:$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)@127.0.0.1:5434/crater" \
  .venv/bin/python scripts/enqueue.py    # tiles: 450, inserted: 450
cat > /tmp/moon-step2/park.sh <<'EOF'
docker exec -i db psql -U crater -d crater -v ON_ERROR_STOP=1 < /opt/moon/step2/setup.sql
EOF
remote /tmp/moon-step2/park.sh "$DB_ID"    # UPDATE 450, INSERT 0 1, CREATE TABLE
```

- What: adds the 450 jobs through a private tunnel, then holds them back until the workers are ready. If it says `inserted: 0`, stop: it reached the wrong database. Close the tunnel afterwards with Ctrl+C.
- Cost: only machine time. Undo: H3 deletes it.

**G7. Put Docker and our image on the four workers.**

```sh
cat > /tmp/moon-step2/prepare-worker.sh <<'EOF'
set -e
export AWS_DEFAULT_REGION=us-east-2
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
REGISTRY=$ACCOUNT.dkr.ecr.us-east-2.amazonaws.com
dnf install -y -q docker > /dev/null && systemctl enable -q --now docker
aws s3 sync "s3://moon-craters-$ACCOUNT/step2" /opt/moon/step2 --only-show-errors
aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY" 2> /dev/null
docker pull -q "$REGISTRY/moon-worker:step1" > /dev/null && echo "image ready"
EOF
remote /tmp/moon-step2/prepare-worker.sh "${WORKERS[@]}"    # four times "image ready"
```

- What: all four do this at the same time. No worker starts yet. The image is the one from step 1.
- Cost: only machine time. Undo: H3 deletes it.

### Part H: measure, save, delete

**H0. The timed runs.**

```sh
DB_IP=$(aws ec2 describe-instances --instance-ids "$DB_ID" --query "Reservations[0].Instances[0].PrivateIpAddress" --output text)
{ echo "DB_IP=$DB_IP"; cat <<'EOF'
set -e
export AWS_DEFAULT_REGION=us-east-2
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
PW=$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)
export DATABASE_URL="postgresql://crater:$PW@$DB_IP:5432/crater?application_name=worker"
export TILES_BUCKET="moon-craters-$ACCOUNT"
docker run -d --name worker -v hf_cache:/root/.cache/huggingface \
  -v /opt/moon/step2/bench_worker.py:/app/bench_worker.py:ro \
  -e DATABASE_URL -e TILES_BUCKET -e AWS_DEFAULT_REGION \
  "$ACCOUNT.dkr.ecr.us-east-2.amazonaws.com/moon-worker:step1" python bench_worker.py > /dev/null && echo started
EOF
} > /tmp/moon-step2/start-worker.sh
for n in 1 2 4; do echo "bash /opt/moon/step2/bench.sh $n" > /tmp/moon-step2/bench-$n.sh; done

remote /tmp/moon-step2/start-worker.sh "${WORKERS[@]:0:1}"    # worker 1
remote /tmp/moon-step2/bench-1.sh "$DB_ID"                    # 3 runs, about 9 minutes

remote /tmp/moon-step2/start-worker.sh "${WORKERS[@]:1:1}"    # add worker 2
remote /tmp/moon-step2/bench-2.sh "$DB_ID"                    # 3 runs, about 5 minutes

remote /tmp/moon-step2/start-worker.sh "${WORKERS[@]:2:2}"    # add workers 3 and 4
remote /tmp/moon-step2/bench-4.sh "$DB_ID"                    # 3 runs, about 3 minutes
```

- What: starts one worker and does 3 runs, then the same with two and with four. After each group it prints a table with every run so far.
- Pass: all 9 rows say 450 done, 0 failed, 1 attempt, 17,886 crater detections, and the same fingerprint. If a row differs, stop and look before deleting anything.
- If it prints `STOP: ... workers ready`, a worker did not start: `echo 'docker logs --tail 20 worker' > /tmp/moon-step2/logs.sh && remote /tmp/moon-step2/logs.sh "${WORKERS[@]}"`
- Cost: only machine time. Undo: nothing to undo; running a group twice stops at the results table instead of overwriting it.

**H1. Save the results in S3 and on the Mac.**

```sh
cat > /tmp/moon-step2/backup.sh <<'EOF'
set -e
export AWS_DEFAULT_REGION=us-east-2
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
docker exec db pg_dump -U crater -d crater > /tmp/step2.sql
aws s3 cp /tmp/step2.sql "s3://moon-craters-$ACCOUNT/backups/step2.sql" --only-show-errors
sha256sum /tmp/step2.sql
EOF
remote /tmp/moon-step2/backup.sh "$DB_ID"
aws s3 cp "s3://$BUCKET/backups/step2.sql" output/aws_step2.sql
shasum -a 256 output/aws_step2.sql    # must match the line above
```

- What: saves the whole database, including the table of all 9 runs. `output/` is ignored by git.
- Cost: under $0.01.
- Undo: `aws s3 rm "s3://$BUCKET/backups/step2.sql"; rm output/aws_step2.sql`

**H2. Test the backup on the Mac.**

```sh
docker compose exec -T db createdb -U crater restore_test
docker compose exec -T db psql -U crater -d restore_test -q -v ON_ERROR_STOP=1 < output/aws_step2.sql > /dev/null
docker compose exec -T db psql -U crater -d restore_test -c "SELECT * FROM bench_runs ORDER BY workers, run"    # all 9 runs
docker compose exec -T db dropdb -U crater restore_test
```

- What: loads the backup into a new, temporary database and drops only that one. The `crater` database is not touched. If `createdb` fails, stop.
- Cost: free. Undo: nothing to undo.

**H3. Delete all five machines. Hourly billing stops here.**

```sh
aws ec2 terminate-instances --instance-ids "$DB_ID" "${WORKERS[@]}" --query "TerminatingInstances[].[InstanceId,CurrentState.Name]" --output text
aws ec2 wait instance-terminated --instance-ids "$DB_ID" "${WORKERS[@]}"
aws ec2 revoke-security-group-ingress --group-id "$SG" --protocol tcp --port 5432 --source-group "$SG"
```

- What: deletes the machines and their disks, then closes the firewall again. If step 3 follows straight away, wait with this: step 3 needs the same machines.
- Cost: free. Undo: this **cannot be undone**.

**H4. Prove that nothing is left.** All three must print `[]`.

```sh
aws ec2 describe-instances --filters Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query "Reservations[].Instances[].InstanceId"
aws ec2 describe-volumes --query "Volumes[].VolumeId"
aws ec2 describe-addresses --query "Addresses[].PublicIp"
```

- What: looks for any machine, disk or reserved address in Ohio.
- Cost: free. Undo: nothing to undo.

## Step 3 commands

**Status: done on 2026-12-23, results above.** Goal: lose a worker machine in the middle of a run and show that no tile is lost. It uses the step 2 machines, so run it after H0, H1 and H2 but **before H3**.

### How we make sure the worker dies holding a tile

Simply deleting a machine is not a reliable test. A normal shutdown can take longer than the rest of the 45-second run, and the worker could finish its tile meanwhile. So, in this order:

1. **Freeze** worker-1 in the middle of the run (`docker pause`). It stops mid-instruction.
2. **Ask the database** whether worker-1 holds a tile. If it was caught between two tiles, unfreeze it and try again.
3. **Kill it while frozen** (`kill -9`). It never runs another instruction, so it cannot save or tidy up.
4. **Delete its machine**, skipping the normal shutdown.

The workers here run the normal, unchanged `worker.py`, with its 5-minute lease and 5-second waits. The gate row from step 2 is removed at the moment the tiles are released. After that, only `should_quit()` keeps the idle workers alive for the 5 minutes, so this tests the real recovery code.

The scripts were tested on the Mac with 40 tiles, 3 workers and the lease shortened to 60 seconds: one tile stuck, taken over after 60.3 s with `attempts` = 2, 40 of 40 done, and both survivors then quit normally.

**Cost:** about 15 more minutes of machines that are already running, roughly **$0.10**. The 3-hour shutdown timer started in G4, so check that at least 30 minutes are left.

**To stop halfway:** the same block as in step 2.

**J1. Replace the timing workers with normal ones.**

```sh
mkdir -p /tmp/moon-step3
DB_IP=$(aws ec2 describe-instances --instance-ids "$DB_ID" --query "Reservations[0].Instances[0].PrivateIpAddress" --output text)
{ echo "DB_IP=$DB_IP"; cat <<'EOF'
export AWS_DEFAULT_REGION=us-east-2
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
PW=$(aws ssm get-parameter --name /moon/db-password --with-decryption --query Parameter.Value --output text)
export DATABASE_URL="postgresql://crater:$PW@$DB_IP:5432/crater?application_name=worker"
export TILES_BUCKET="moon-craters-$ACCOUNT"
IMAGE="$ACCOUNT.dkr.ecr.us-east-2.amazonaws.com/moon-worker:step1"
EOF
} > /tmp/moon-step3/settings.sh

echo 'docker rm -f worker' > /tmp/moon-step3/stop.sh
remote /tmp/moon-step3/stop.sh "${WORKERS[@]}"

cat > /tmp/moon-step3/reset.sh <<'EOF'
docker exec -i db psql -U crater -d crater -v ON_ERROR_STOP=1 <<'SQL'
-- Back to the start: 450 parked tiles, the gate, and an empty log for this test.
DELETE FROM tiles WHERE image_path = 'gate';
UPDATE tiles SET status = 'failed', last_error = 'parked';
INSERT INTO tiles (image_path, center_lat, center_lon, m_per_px, status, claimed_by, claimed_at)
VALUES ('gate', 0, 0, 100, 'processing', 'gate', 'infinity');
CREATE TABLE IF NOT EXISTS kill_test (
    event text, seen_at timestamptz, done_so_far int, image_path text, status text,
    claimed_by text, attempts int, claimed_at timestamptz
);
TRUNCATE kill_test;
SQL
EOF
remote /tmp/moon-step3/reset.sh "$DB_ID"    # DELETE 1, UPDATE 450, INSERT 0 1, CREATE TABLE, TRUNCATE TABLE

for n in 1 2 3 4; do
  { cat /tmp/moon-step3/settings.sh; echo "docker run -d --name worker --hostname worker-$n -v hf_cache:/root/.cache/huggingface -e DATABASE_URL -e TILES_BUCKET -e AWS_DEFAULT_REGION \"\$IMAGE\" > /dev/null && echo worker-$n started"; } > /tmp/moon-step3/start-$n.sh
  remote /tmp/moon-step3/start-$n.sh "${WORKERS[@]:$((n-1)):1}"
done
```

- What: stops the timing workers, parks the 450 tiles again, and starts four normal workers named `worker-1` to `worker-4`. The names appear in the database as `worker-1:1` and so on. The step 2 results table is not touched.
- Cost: only machine time. Undo: H3 deletes it.

**J2. Write the two scripts.** This only creates files on the Mac.

```sh
cat > /tmp/moon-step3/victim-body.sh <<'EOF'
# Runs on worker-1's machine. Kills the worker while it holds a tile.
ask() {    # ask the database one question
  docker run --rm -e DATABASE_URL "$IMAGE" python -c "
import os, sys, psycopg
row = psycopg.connect(os.environ['DATABASE_URL'].replace('=worker', '=checker')).execute(sys.argv[1]).fetchone()
print(*row) if row else None" "$1"
}
# 1. Wait until the run is well under way.
for i in $(seq 120); do
  [ "$(ask "SELECT count(*) FROM tiles WHERE status = 'done'")" -ge "${AFTER:-100}" ] && break; sleep 1
done
# 2. Freeze the worker, then ask the database whether it holds a tile. If not, try again.
for try in $(seq 10); do
  docker pause worker > /dev/null; sleep 1
  held=$(ask "SELECT image_path, status, claimed_by, attempts FROM tiles WHERE status = 'processing' AND claimed_by = 'worker-1:1'")
  [ -n "$held" ] && break
  docker unpause worker > /dev/null; sleep 0.3
done
[ -n "$held" ] || { echo "STOP: worker-1 was never caught holding a tile"; exit 1; }
# 3. Kill it while it is still frozen. It never runs another instruction.
kill -9 "$(docker inspect -f '{{.State.Pid}}' worker)"; sleep 1
echo "worker-1 died holding: $held"
echo "still running? $(docker inspect -f '{{.State.Running}}, exit code {{.State.ExitCode}}' worker)"
EOF
cat /tmp/moon-step3/settings.sh /tmp/moon-step3/victim-body.sh > /tmp/moon-step3/victim.sh
cat > /tmp/moon-step3/watch.sh <<'EOF'
# Runs on the database machine. Releases the tiles, then records what happens.
DB=${DB:-crater}; C=${CONTAINER:-db}; N=${N:-4}
q() { docker exec -i "$C" psql -U crater -d "$DB" -v ON_ERROR_STOP=1 -qAt "$@"; }
note() {    # note EVENT CONDITION: log the first tile that matches, and print its path
  q -c "INSERT INTO kill_test SELECT '$1', now(), (SELECT count(*) FROM tiles WHERE status = 'done'),
        image_path, status, claimed_by, attempts, claimed_at FROM tiles WHERE $2 LIMIT 1 RETURNING image_path"
}
for i in $(seq 240); do
  ready=$(q -c "SELECT count(*) FROM pg_stat_activity WHERE application_name = 'worker' AND datname = '$DB'")
  [ "$ready" = "$N" ] && break; sleep 1
done
[ "$ready" = "$N" ] || { echo "STOP: $ready workers ready, expected $N"; exit 1; }
sleep 2
# Release all tiles and remove the gate together. From here on, only should_quit() keeps
# an idle worker alive.
q -c "UPDATE tiles SET status = 'pending', attempts = 0, claimed_by = NULL, claimed_at = NULL, result = NULL,
      model_id = NULL, last_error = NULL, finished_at = NULL WHERE image_path <> 'gate';
      DELETE FROM tiles WHERE image_path = 'gate'" || exit 1
stuck=""; late=""
for i in $(seq 450); do    # at most 15 minutes
  [ -z "$stuck" ] && stuck=$(note 'stuck' "status = 'processing' AND claimed_at < now() - interval '20 seconds'")
  [ -z "$late" ] && late=$(note 'still stuck' "status = 'processing' AND claimed_at < now() - interval '${LATE:-280} seconds'")
  left=$(q -c "SELECT count(*) FROM tiles WHERE status IN ('pending', 'processing')")
  [ "$left" = 0 ] && break; sleep 2
done
[ "$left" = 0 ] || { echo "STOP: $left tiles unfinished after 15 minutes"; exit 1; }
[ -n "$stuck" ] || { echo "STOP: no tile was ever stuck"; exit 1; }
note 'taken over' "image_path = '$stuck'" > /dev/null

show() { docker exec "$C" psql -U crater -d "$DB" -c "$1"; }
show "SELECT event, seen_at::time(0), done_so_far, image_path, status, claimed_by, attempts, claimed_at::time(0) FROM kill_test ORDER BY seen_at"
show "SELECT max(claimed_at) - min(claimed_at) AS wait_before_takeover FROM kill_test"
show "SELECT count(*) FILTER (WHERE status = 'done') AS done, count(*) FILTER (WHERE status <> 'done') AS not_done,
      count(*) FILTER (WHERE attempts = 1) AS once, count(*) FILTER (WHERE attempts = 2) AS twice, sum(jsonb_array_length(result)) AS craters,
      left(md5(string_agg(image_path || ':' || jsonb_array_length(result), ',' ORDER BY image_path)), 8) AS fingerprint FROM tiles"
show "SELECT claimed_by, count(*) AS tiles FROM tiles GROUP BY 1 ORDER BY 1"
EOF
```

- What: `victim.sh` freezes and kills worker-1. `watch.sh` releases the tiles and writes down what it sees in a `kill_test` table.
- Cost: free. Undo: `rm -r /tmp/moon-step3`

**J3. Kill worker-1 mid-run. This deletes one machine for good.**

```sh
remote /tmp/moon-step3/victim.sh "${WORKERS[@]:0:1}" > /tmp/moon-step3/victim.out &
VICTIM=$!
sleep 5
remote /tmp/moon-step3/watch.sh "$DB_ID" > /tmp/moon-step3/watch.out &
WATCH=$!

wait $VICTIM; cat /tmp/moon-step3/victim.out
if grep -q "died holding" /tmp/moon-step3/victim.out; then
  aws ec2 terminate-instances --skip-os-shutdown --instance-ids "${WORKERS[@]:0:1}" --query "TerminatingInstances[].CurrentState.Name" --output text
else
  echo "worker-1 was not killed: nothing deleted"
fi
wait $WATCH; cat /tmp/moon-step3/watch.out    # takes about 6 minutes
```

- What: worker-1 is killed once 100 tiles are done, and then its machine is deleted. The other three finish the rest, wait, and take over the stuck tile.
- What to look for:

  | You want to see | Where |
  |---|---|
  | The tile stuck under the dead worker's name | rows `stuck` and `still stuck`: `processing`, `worker-1:1`, attempts 1. The second is taken after 280 s and should show 449 done. |
  | Another worker takes it over after 5 minutes | row `taken over`: `done`, a different worker, attempts **2**. `wait_before_takeover` should be 5:00 to about 5:05. |
  | Nothing lost | done **450**, not_done 0, once 449, twice 1, craters **17,886**, and the same fingerprint as in step 2 |

- If it says `STOP: worker-1 was never caught`, nothing was deleted and the run finishes normally. Do J1 and J3 again.
- Cost: only machine time. Undo: the deleted machine cannot be brought back. It holds nothing we need.

**J4. Check that the survivors quit by themselves.**

```sh
cat > /tmp/moon-step3/survivors.sh <<'EOF'
docker logs worker 2>&1 | grep -E "waiting|finished"
docker inspect -f 'state: {{.State.Status}}, exit code {{.State.ExitCode}}' worker
EOF
remote /tmp/moon-step3/survivors.sh "${WORKERS[@]:1:3}"
```

- What: each should say it waited, then finished, with state `exited` and exit code 0. That shows `should_quit()` said no while the tile was stuck, and yes once everything was done.
- Cost: free. Undo: nothing to undo; it only looks.

**J5. Save, test the backup, delete everything.**

```sh
sed 's/step2/step3/g' /tmp/moon-step2/backup.sh > /tmp/moon-step3/backup.sh
remote /tmp/moon-step3/backup.sh "$DB_ID"
aws s3 cp "s3://$BUCKET/backups/step3.sql" output/aws_step3.sql
shasum -a 256 output/aws_step3.sql    # must match the line above
```

Then test it as in H2, using `output/aws_step3.sql` and `SELECT * FROM kill_test ORDER BY seen_at`. This backup also contains the step 2 timings. When it passes, run **H3** and **H4**.

- Cost: under $0.01.
- Undo: `aws s3 rm "s3://$BUCKET/backups/step3.sql"; rm output/aws_step3.sql`

## Shutting down

- **After each session:** back up Postgres to S3, terminate worker-only machines, stop the Postgres machine. A stopped machine still pays for its disk.
- **At the end:** download the results, then delete machines, disks, snapshots, the S3 bucket, ECR images, the stored password and any reserved IP addresses. Check Billing over the next two days.
- Budget alerts [update only every 8 to 12 hours](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) and do not stop anything, so shutting down is manual.
