# Deploying GIKI Marketplace to AWS

This guide sets up AWS once. After that, every push to `main` deploys automatically.

## How it works

```
git push to main
   │
   ▼
GitHub Actions (.github/workflows/ci-cd.yml)
   1. Lint + unit tests (pytest)      2. Browser end-to-end test
   3. Build the Docker image and smoke-test it
   4. Push the image to Amazon ECR
   5. Deploy: tell the EC2 server through AWS Systems Manager to pull the image and restart
   │
   ▼
EC2 server (/opt/giki): docker compose runs two containers
   caddy (ports 80/443, automatic HTTPS)  ──►  app (Flask + Waitress, port 8000)
   The SQLite database and photos live in the "app_data" Docker volume on the server's disk.
```

- **Why EC2 and not App Runner or ECS?** The app stores its data in an SQLite file and saves photos to disk. On App Runner and ECS the disk is wiped whenever the app restarts, so the data would be lost. An EC2 server keeps its disk.
- **How does GitHub sign in to AWS?** Either with an IAM user's access key, stored as a GitHub secret (this works on the AWS Free plan), or keylessly with a short-lived OIDC token (this needs the Paid plan). See step 7.
- **Why no SSH?** The deploy runs through Systems Manager, so the server needs no SSH port and no SSH key.

Throughout this guide, replace these placeholders with your own values:

| Placeholder | Where to find it |
|---|---|
| `REGION` | The region you work in, e.g. `ap-south-1` (Mumbai). It's shown at the top right of the AWS console. **Use the same region for every step.** |
| `ACCOUNT_ID` | Your 12-digit account number. Click your name at the top right of the console. |
| `INSTANCE_ID` | Your server's ID, e.g. `i-0abc123…`. You get it in step 3. |

---

## 1. Create the image repository (ECR)

1. Open **Amazon ECR** and go to **Private registry → Repositories → Create repository**.
2. Set **Repository name** to `giki-marketplace`.
3. Keep **Tag immutability** set to **Mutable**. The pipeline updates the `latest` tag on every deploy.
4. Click **Create**.

## 2. Create the server's role

This role lets the server download images from ECR and receive deploy commands.

1. Open **IAM → Roles → Create role**.
2. For **Trusted entity type**, choose **AWS service**. For **Use case**, choose **EC2**, then click **Next**.
3. Tick these two policies, then click **Next**:
   - `AmazonSSMManagedInstanceCore`
   - `AmazonEC2ContainerRegistryReadOnly`
4. Set **Role name** to `giki-ec2-role` and click **Create role**.

## 3. Launch the server (EC2)

Open **EC2 → Instances → Launch instances** and fill in the form:

| Setting | Value |
|---|---|
| Name | `giki-marketplace` |
| Image (AMI) | **Amazon Linux 2023**, 64-bit **(x86)** |
| Instance type | `t3.small` (2 GB RAM). `t3.micro` (1 GB) also works and is cheaper. |
| Key pair | **Proceed without a key pair**. You'll use Session Manager instead of SSH. |
| Network settings | Create a security group. **Untick** "Allow SSH traffic". **Tick** "Allow HTTPS traffic from the internet" and "Allow HTTP traffic from the internet". |
| Storage | 20 GiB, gp3 |
| Advanced details → IAM instance profile | `giki-ec2-role` |
| Advanced details → User data | Paste the whole of [`deploy/ec2-user-data.sh`](ec2-user-data.sh). It installs Docker on the first boot. |

Click **Launch instance**. Open the new instance and copy its **Instance ID**; that is your `INSTANCE_ID`.

> If you choose an ARM instance (`t4g.*`), change `platforms: linux/amd64` to `linux/arm64` in `.github/workflows/ci-cd.yml`.

## 4. Give the server a fixed IP address (Elastic IP)

1. Open **EC2 → Network & Security → Elastic IPs → Allocate Elastic IP address**, then click **Allocate**.
2. Select the new address and choose **Actions → Associate Elastic IP address**.
3. Choose your instance and click **Associate**.
4. Note the IP address for the next step.

## 5. Point your domain at the server

At your domain provider (Route 53, Namecheap, DuckDNS, …), create an **A record** for your domain, e.g. `market.example.com`, with the Elastic IP as its value.

DNS changes can take several minutes to take effect. Caddy can only get the HTTPS certificate once the domain points at the server.

> **No domain?** Skip this step and leave `DOMAIN` empty in step 6. The site will be served over plain HTTP at `http://<Elastic IP>`.

## 6. Create the server's settings file (once)

1. Open **EC2 → Instances**, select the server, and choose **Connect → Session Manager → Connect**.
   - If the **Connect** button is greyed out, wait 2–3 minutes for the server to finish booting and try again.
2. In the browser terminal, become root and check that Docker was installed:

```bash
sudo -i
tail -n 3 /var/log/cloud-init-output.log    # should end with "GIKI server ready"
docker compose version
```

3. Write the settings file, replacing the domain and password with your own. Paste the block exactly as it is: the closing `EOF` must start at the beginning of its line.

```bash
cd /opt/giki
cat > .env <<'EOF'
DOMAIN=market.example.com
GIKI_COOKIE_SECURE=true
GIKI_DEV_MODE=false
GIKI_SEED_DEMO=false
GIKI_ADMIN_EMAIL=admin@giki.edu.pk
GIKI_ADMIN_PASSWORD='choose-a-strong-password-1'
EOF
chmod 600 .env
```

What each setting does:

| Setting | Meaning |
|---|---|
| `DOMAIN` | Your domain. Leave it empty if you have none, and then also set `GIKI_COOKIE_SECURE=false`. |
| `GIKI_COOKIE_SECURE=true` | Sign-in cookies are sent over HTTPS only. |
| `GIKI_DEV_MODE=false` | Sign-up and password-reset codes are no longer shown on screen. **Set up email too (next section), otherwise new students can't finish signing up.** |
| `GIKI_SEED_DEMO=false` | Starts with an empty marketplace containing only the admin account. Use `true` if you want the demo accounts and listings, for example for a class demo. Note that the demo users' passwords are public in the README. |
| `GIKI_ADMIN_PASSWORD` | The admin's password on the **first** start. After that, change it in Account Settings. Keep the single quotes. |

### Email

New students need the code from a verification email before they can sign in. Any SMTP service works. With a Gmail account:

1. Turn on **2-Step Verification** for the Google account, then create an **app password** at `https://myaccount.google.com/apppasswords`.
2. Add these lines to `/opt/giki/.env`, with your own values:

```bash
cat >> .env <<'EOF'
GIKI_PUBLIC_URL=https://market.example.com
GIKI_SMTP_HOST=smtp.gmail.com
GIKI_SMTP_USER=you@gmail.com
GIKI_SMTP_PASSWORD='your app password'
EOF
```

3. If the site is already running, apply it with `docker compose up -d`.
4. Test it: create an account on the site with a real GIKI address and check that the code arrives. It may land in the spam folder.

- `GIKI_PUBLIC_URL` is the address students use, without a slash at the end. Without a domain, use `http://<Elastic IP>`.
- Other services may need `GIKI_SMTP_PORT`, `GIKI_SMTP_SECURITY` (`starttls`, `ssl` or `none`) or `GIKI_MAIL_FROM` (if the sender differs from the user name).
- Gmail allows about 500 emails a day.

Until email is set up, each email is written to the app log instead. You can read a student's code there and pass it on:

```bash
docker compose logs app | grep "EMAIL NOT SENT"
```

## 7. Let GitHub sign in to AWS

There are two ways. Do **one** of them.

- **7A, access key:** works on the AWS **Free plan**. GitHub stores a long-lived AWS key as a secret.
- **7B, OIDC role:** keyless and more secure, but AWS only allows identity providers on the **Paid plan**.

### 7A. Access key (works on the Free plan)

1. Open **IAM → Users → Create user**. Set **User name** to `giki-github-deploy`. Leave console access off, and click **Next**.
2. On the permissions page, click **Next** without choosing anything, then click **Create user**.
3. Open the new user and choose **Add permissions → Create inline policy → JSON**.
4. Paste the contents of [`deploy/aws/github-deploy-policy.json`](aws/github-deploy-policy.json). Before saving, replace every `REGION`, `ACCOUNT_ID` and `INSTANCE_ID` in it.
5. Click **Next**, name the policy `giki-deploy`, and click **Create policy**.
6. On the user's **Security credentials** tab, choose **Create access key**.
   - Choose **Application running outside AWS**, then click **Next** and **Create access key**.
   - Copy both the **Access key ID** and the **Secret access key**. AWS shows the secret only once.
7. In GitHub, open the repository and go to **Settings → Secrets and variables → Actions**. On the **Secrets** tab, create these two repository secrets:

| Name | Value |
|---|---|
| `AWS_ACCESS_KEY_ID` | The access key ID |
| `AWS_SECRET_ACCESS_KEY` | The secret access key |

The key can only push the `giki-marketplace` image and send commands to this one server.

Keep the key secret. Never put it in a file in the repository. If it leaks, open the user's **Security credentials** tab, deactivate and delete the key, and create a new one.

You can now skip 7B and go to step 8. In step 8, **don't** create `AWS_ROLE_ARN`.

### 7B. OIDC role (keyless; needs the Paid plan)

1. Open **IAM → Identity providers → Add provider**.
   - **Provider type:** OpenID Connect
   - **Provider URL:** `https://token.actions.githubusercontent.com`
   - **Audience:** `sts.amazonaws.com`

   Click **Add provider**.
2. Open **IAM → Roles → Create role** and choose **Web identity**.
   - **Identity provider:** `token.actions.githubusercontent.com`
   - **Audience:** `sts.amazonaws.com`
   - **GitHub organization:** `asaadarfan`
   - **GitHub repository:** `GIKI-marketplace`
   - **GitHub branch:** `main`

   Click **Next**. Skip the permissions page by clicking **Next** again.
3. Set **Role name** to `giki-github-deploy` and click **Create role**.

   For reference, the trust policy this creates is in [`deploy/aws/github-oidc-trust-policy.json`](aws/github-oidc-trust-policy.json).
4. Open the new role and choose **Add permissions → Create inline policy → JSON**.
5. Paste the contents of [`deploy/aws/github-deploy-policy.json`](aws/github-deploy-policy.json). Before saving, replace every `REGION`, `ACCOUNT_ID` and `INSTANCE_ID` in it.
6. Click **Next**, name the policy `giki-deploy`, and click **Create policy**.
7. Copy the role's **ARN** (`arn:aws:iam::ACCOUNT_ID:role/giki-github-deploy`).

The role can only be used by workflows on the `main` branch of this repository. It can only push the `giki-marketplace` image and send commands to this one server.

## 8. Tell the pipeline where everything is

In GitHub, open the repository and go to **Settings → Secrets and variables → Actions**. On the **Variables** tab, create these repository variables:

| Name | Value |
|---|---|
| `AWS_REGION` | e.g. `ap-south-1` |
| `ECR_REPOSITORY` | `giki-marketplace` |
| `EC2_INSTANCE_ID` | Your `INSTANCE_ID` |
| `AWS_ROLE_ARN` | **Only if you used 7B:** the role ARN |

The pipeline deploys only once a sign-in is set: either the two secrets from 7A or `AWS_ROLE_ARN` from 7B. Until then, it only tests and builds. If both are set, the access key is used.

## 9. First deploy

1. Push to `main`, or open **Actions → CI/CD → Run workflow**.
2. Watch the run. The **Deploy to EC2** job prints the server's output.
3. Open `https://your-domain`. The first visit can take about 30 seconds while Caddy gets the certificate.
4. Sign in with `GIKI_ADMIN_EMAIL` and `GIKI_ADMIN_PASSWORD`.

## 10. Backups and a cost alarm (recommended)

- **Daily backups:** open **EC2 → Elastic Block Store → Lifecycle Manager → Create lifecycle policy** and choose **EBS snapshot policy**.
  - Target resource type: **Instance**
  - Target tag: `Name = giki-marketplace`
  - Schedule: daily, keep **7** snapshots

  This backs up the server's disk, which holds the database and photos.
- **Cost alarm:** open **Billing and Cost Management → Budgets → Create budget**, choose the **Monthly cost budget** template, and set it to e.g. $20 with your email address.

---

## Day to day

| Task | How |
|---|---|
| Deploy a change | `git push` to `main` |
| Roll back | **Actions → CI/CD**: open an older successful run on `main` → **Re-run all jobs**. That run deploys its own commit again. To go back to a version from before an upgrade of the database, restore the copy too (see below). |
| Look at the server | Connect with Session Manager (step 6), then `sudo -i`, then `cd /opt/giki`. |
| See what's running | `docker compose ps` |
| Follow the app logs | `docker compose logs -f app` |
| Restart | `docker compose restart` |
| Change a setting | Edit `.env`, then run `docker compose up -d` |
| See why email isn't arriving | `docker compose logs app \| grep -i email` |

### After an update that upgrades the database

The app upgrades its database by itself when the new version starts, and first saves a copy of the old one. The log says `Upgrading the database to version 3` (copy saved as `giki_marketplace.db.before-v3`). If you deployed version 2 earlier, a `before-v2` copy may still be there too.

- **Once everything works, delete the copy**, because it contains personal data:

  ```bash
  docker compose exec app rm -f /data/giki_marketplace.db.before-v2 /data/giki_marketplace.db.before-v3
  ```

- **To go back to the old version**, deploy the old commit (see "Roll back" above), then restore the copy. Everything that happened since the upgrade is lost:

  ```bash
  docker compose stop app
  docker compose run --rm --no-deps app sh -c 'cd /data && rm -f giki_marketplace.db-wal giki_marketplace.db-shm && mv giki_marketplace.db.before-v3 giki_marketplace.db'
  docker compose start app
  ```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Not authorized to perform sts:AssumeRoleWithWebIdentity` | The role's trust policy must match `repo:asaadarfan/GIKI-marketplace:ref:refs/heads/main` exactly, including upper and lower case (step 7). |
| `InvalidInstanceId` in the deploy job | The server isn't connected to Systems Manager. Check that `giki-ec2-role` is attached (instance → **Actions → Security → Modify IAM role**) and wait a few minutes. The server should then appear under **Systems Manager → Fleet Manager**. |
| `.env is missing` | Do step 6. |
| `AccessDenied` on `ssm:SendCommand` or ECR | The inline policy still contains a placeholder, or names the wrong region or instance (step 7A.4 or 7B.5). |
| `The security token included in the request is invalid` | The access-key secrets are wrong or the key was deleted. Create a new key (step 7A.6) and update both secrets. |
| Site doesn't load | Check that the security group allows ports 80 and 443 and that the domain points at the Elastic IP. Then check `docker compose logs caddy`. |
| Certificate errors | The domain must point at the server *before* Caddy can get a certificate. Fix the DNS, then run `docker compose restart caddy`. |
| Deploy says the app is not healthy | Run `docker compose logs app`. A common cause is `GIKI_ADMIN_PASSWORD` not meeting the rules (8+ characters with a letter and a digit) when `GIKI_SEED_DEMO=false`, or `GIKI_SMTP_HOST` being set without `GIKI_PUBLIC_URL`. |

## Rough monthly cost (on-demand pricing)

| Item | Cost |
|---|---|
| t3.small / t3.micro server | ≈ $15 / $8 |
| 20 GB disk | ≈ $2 |
| Public IPv4 address | ≈ $3.60 |
| ECR storage, Systems Manager, snapshots | Cents |

Check whether your AWS account has free-tier credits.
