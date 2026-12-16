#!/bin/bash
# EC2 "User data" for Amazon Linux 2023: prepares a fresh server on its first boot.
# Paste this whole file into: Launch instance > Advanced details > User data.
# Log: /var/log/cloud-init-output.log
set -euxo pipefail

dnf -y update
dnf -y install docker
systemctl enable --now docker

# Docker Compose v2 plugin (Amazon Linux 2023 doesn't package it).
arch=$(uname -m)   # x86_64 or aarch64
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-${arch}" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# 1 GB swap: headroom for small instance types during image pulls.
if [ ! -f /swapfile ]; then
  dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile swap swap defaults 0 0' >> /etc/fstab
fi

# The app's deploy folder (the pipeline writes docker-compose.yml + Caddyfile here).
mkdir -p /opt/giki
chmod 700 /opt/giki

docker --version
docker compose version
echo "GIKI server ready"
