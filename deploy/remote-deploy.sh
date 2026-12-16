#!/usr/bin/env bash
# Runs ON the EC2 server, as root, sent there by deploy/ci-deploy.sh.
# Pulls the new image from ECR and restarts the stack in /opt/giki.
#
#   bash deploy.sh <ecr-image:tag> <aws-region>
set -euo pipefail
export HOME="${HOME:-/root}"       # Systems Manager runs commands without HOME; docker login needs it

IMAGE="$1"
REGION="$2"
REGISTRY="${IMAGE%%/*}"
cd "$(dirname "$0")"

if [ ! -f .env ]; then
  echo "ERROR: $(pwd)/.env is missing. Create it once on the server (deploy/AWS_SETUP.md, step 6)." >&2
  exit 1
fi

# Record the version in .env so manual 'docker compose ...' commands use the same image.
tmp=$(mktemp)
grep -v '^APP_IMAGE=' .env > "$tmp" || true
echo "APP_IMAGE=$IMAGE" >> "$tmp"
cat "$tmp" > .env                  # 'cat >' keeps .env's owner and permissions
rm -f "$tmp"

aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

docker compose pull --quiet
docker compose up -d --remove-orphans

# Wait for the app's health check.
cid=$(docker compose ps -q app)
status=unknown
for _ in $(seq 1 45); do
  status=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null || echo unknown)
  [ "$status" = healthy ] && break
  sleep 2
done
if [ "$status" != healthy ]; then
  echo "ERROR: app container is '$status' after the deploy. Last log lines:" >&2
  docker compose logs --tail 80 app >&2
  exit 1
fi

docker compose ps
# Remove old, unused versions of this app only (a rollback re-pulls them from ECR).
docker image prune -af --filter "label=org.opencontainers.image.title=giki-marketplace" >/dev/null
echo "OK: running $IMAGE"
