# AWS plan

Status: **step 1 passed (2026-12-23), step 2 is next.** No machine is running. The bucket, worker image, password, role and firewall are kept for step 2. Goal: run the pipeline on several real machines, prove that it survives losing one, then process the whole Moon between 45°S and 45°N.

## Decisions (2026-12-22)

- **Region: `us-east-2` (Ohio).** Everything goes there, S3 included, so tiles move between S3 and the machines without a transfer charge.
- **Never upgrade to the paid plan.** If something needs it, we do without. The account uses AWS's [new sign-up](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html): a Builder ID owns it, there is no root user, and AWS already manages an organization behind it. We do not activate advanced AWS features or create an organization ourselves.
- **Stop at $25 spent.** Budget alerts at $10 and $25.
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

## Shutting down

- **After each session:** back up Postgres to S3, terminate worker-only machines, stop the Postgres machine. A stopped machine still pays for its disk.
- **At the end:** download the results, then delete machines, disks, snapshots, the S3 bucket, ECR images, the stored password and any reserved IP addresses. Check Billing over the next two days.
- Budget alerts [update only every 8 to 12 hours](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) and do not stop anything, so shutting down is manual.
