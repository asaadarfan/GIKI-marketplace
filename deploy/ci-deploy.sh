#!/usr/bin/env bash
# Runs in GitHub Actions (deploy job). Sends docker-compose.yml, Caddyfile and
# remote-deploy.sh to the EC2 server through AWS Systems Manager (no SSH needed),
# runs the deploy there, waits for it and prints the server's output.
#
# Needs: IMAGE (full ECR image:tag), INSTANCE_ID, AWS_REGION, and AWS credentials.
set -euo pipefail

: "${IMAGE:?IMAGE is not set}"
: "${INSTANCE_ID:?Set the EC2_INSTANCE_ID repository variable}"
: "${AWS_REGION:?Set the AWS_REGION repository variable}"
REMOTE_DIR=/opt/giki

b64() { base64 -w0 "$1"; }

# The files travel base64-encoded so no quoting can break them.
params=$(jq -n \
  --arg compose "$(b64 docker-compose.yml)" \
  --arg caddy "$(b64 Caddyfile)" \
  --arg script "$(b64 deploy/remote-deploy.sh)" \
  --arg image "$IMAGE" --arg region "$AWS_REGION" --arg dir "$REMOTE_DIR" \
  '{
     commands: [
       "set -eu",
       "mkdir -p \($dir) && cd \($dir)",
       "echo \($compose) | base64 -d > docker-compose.yml",
       "echo \($caddy) | base64 -d > Caddyfile",
       "echo \($script) | base64 -d > deploy.sh",
       "bash deploy.sh \($image) \($region)"
     ],
     executionTimeout: ["900"]
   }')

command_id=$(aws ssm send-command \
  --region "$AWS_REGION" \
  --instance-ids "$INSTANCE_ID" \
  --document-name AWS-RunShellScript \
  --comment "deploy ${GITHUB_SHA:-manual}" \
  --parameters "$params" \
  --query Command.CommandId --output text)
echo "SSM command $command_id sent to $INSTANCE_ID"

status=Pending
for _ in $(seq 1 120); do          # up to 10 minutes
  sleep 5
  status=$(aws ssm get-command-invocation --region "$AWS_REGION" \
             --command-id "$command_id" --instance-id "$INSTANCE_ID" \
             --query Status --output text 2>/dev/null || echo Pending)
  case "$status" in
    Pending|InProgress|Delayed) continue ;;
    *) break ;;
  esac
done

echo "----- server output -----"
aws ssm get-command-invocation --region "$AWS_REGION" \
  --command-id "$command_id" --instance-id "$INSTANCE_ID" \
  --query '[StandardOutputContent, StandardErrorContent]' --output text || true
echo "-------------------------"

if [ "$status" != "Success" ]; then
  echo "Deploy failed: SSM status is '$status'." >&2
  exit 1
fi
echo "Deployed $IMAGE"
