#!/bin/bash
# One-time setup of a fresh Ubuntu 24.04 Hostinger VPS. Run as root once.
# Result: Docker, firewall closed except SSH (key only), automatic security updates, fail2ban, swap.
set -euo pipefail

apt-get update
apt-get -y upgrade
apt-get -y install ca-certificates curl ufw fail2ban unattended-upgrades rclone git

# Docker (official repo)
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get -y install docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl enable --now docker

# admin user with the SSH key root already has (Hostinger puts the key you add in its panel there)
id comfort >/dev/null 2>&1 || adduser --disabled-password --gecos "" comfort
usermod -aG docker,sudo comfort
mkdir -p /home/comfort/.ssh
cp /root/.ssh/authorized_keys /home/comfort/.ssh/authorized_keys
chown -R comfort:comfort /home/comfort/.ssh && chmod 700 /home/comfort/.ssh && chmod 600 /home/comfort/.ssh/authorized_keys

# SSH: keys only, no root login. Check you can log in as comfort BEFORE closing this session.
cat > /etc/ssh/sshd_config.d/90-comfort.conf <<'EOF'
PasswordAuthentication no
PermitRootLogin no
KbdInteractiveAuthentication no
EOF
systemctl reload ssh

# firewall: nothing in except SSH (the app is reached only through the Cloudflare tunnel)
ufw default deny incoming
ufw default allow outgoing
ufw limit OpenSSH
ufw --force enable

# security updates by themselves; fail2ban guards SSH
dpkg-reconfigure -f noninteractive unattended-upgrades
systemctl enable --now fail2ban

# 2 GB swap as a safety net
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

timedatectl set-timezone Asia/Dubai
echo "done: log in as 'comfort' with your key in a NEW window before closing this one"
