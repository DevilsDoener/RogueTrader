#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID != 0 || $# != 2 || ! $1 =~ ^[a-z][a-z0-9_-]{0,30}$ || $1 == root ]]; then
    echo "Usage (root): bash bootstrap.sh DEPLOY_USER SSH_PUBLIC_KEY_FILE|--harden-ssh" >&2
    exit 2
fi
deploy_user=$1
key_file=$2
home_dir=$(getent passwd "$deploy_user" | cut -d: -f6 || true)
if [[ $key_file == --harden-ssh ]]; then
    # Run only after a separate SSH session as the deploy user succeeded.
    [[ -n $home_dir && -s $home_dir/.ssh/authorized_keys ]]
    ssh-keygen -l -f "$home_dir/.ssh/authorized_keys" >/dev/null
    dropin=/etc/ssh/sshd_config.d/00-rogue-trader.conf
    if [[ -e $dropin ]]; then
        cmp -s "$dropin" <(printf '%s\n' 'PermitRootLogin no' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no')
    else
        printf '%s\n' 'PermitRootLogin no' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' > "$dropin"
    fi
    if ! sshd -t || ! sshd -T | grep -Fxq 'pubkeyauthentication yes' ||
       ! sshd -T | grep -Fxq 'permitrootlogin no' ||
       ! sshd -T | grep -Fxq 'passwordauthentication no' ||
       ! sshd -T | grep -Fxq 'kbdinteractiveauthentication no'; then
        mv "$dropin" "$dropin.disabled"
        echo 'SSH configuration rejected. Existing SSH service left running.' >&2
        exit 1
    fi
    systemctl reload ssh
    exit
fi

. /etc/os-release
if [[ $ID != ubuntu || $VERSION_ID != 24.04 ]]; then
    echo 'This setup script requires Ubuntu 24.04.' >&2
    exit 2
fi
ssh-keygen -l -f "$key_file" >/dev/null
if [[ -z $home_dir ]]; then
    useradd --create-home --shell /bin/bash "$deploy_user"
    home_dir=$(getent passwd "$deploy_user" | cut -d: -f6)
fi
deploy_group=$(id -gn "$deploy_user")
install -d -m 700 -o "$deploy_user" -g "$deploy_group" "$home_dir/.ssh"
authorized_keys="$home_dir/.ssh/authorized_keys"
touch "$authorized_keys"
chown "$deploy_user:$deploy_group" "$authorized_keys"
chmod 600 "$authorized_keys"
while IFS= read -r key || [[ -n $key ]]; do
    key=${key%$'\r'}
    [[ -z $key ]] && continue
    grep -Fxq -- "$key" "$authorized_keys" || printf '%s\n' "$key" >> "$authorized_keys"
done < "$key_file"

timedatectl set-timezone Europe/Berlin
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends ca-certificates curl ufw unattended-upgrades fail2ban python3-systemd

install -d -m 0755 /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: noble
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
apt-get update
apt-get install -y --no-install-recommends docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
usermod -aG docker "$deploy_user"
install -d -m 0700 -o "$deploy_user" -g "$deploy_group" \
    /opt/rogue-trader /opt/rogue-trader/incoming /opt/rogue-trader/releases

install -d /etc/docker
python3 - <<'PYTHON'
import json
from pathlib import Path

path = Path("/etc/docker/daemon.json")
settings = json.loads(path.read_text()) if path.exists() else {}
settings.setdefault("log-driver", "json-file")
if settings["log-driver"] == "json-file":
    logs = settings.setdefault("log-opts", {})
    logs.setdefault("max-size", "10m")
    logs.setdefault("max-file", "5")
path.write_text(json.dumps(settings, indent=2) + "\n")
PYTHON
dockerd --validate --config-file=/etc/docker/daemon.json
systemctl enable --now docker
# Reload policy on an existing daemon without stopping containers.
systemctl reload docker

cat > /etc/fail2ban/jail.d/rogue-trader-sshd.local <<'EOF'
[sshd]
enabled = true
backend = systemd
EOF
systemctl enable --now fail2ban
systemctl reload fail2ban
cat > /etc/apt/apt.conf.d/52rogue-trader-updates <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
systemctl enable --now apt-daily-upgrade.timer

ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
ufw --force enable

read -r _ memory_kib _ < /proc/meminfo
if (( memory_kib < 2000000 )) && [[ $(wc -l < /proc/swaps) == 1 ]]; then
    if [[ ! -e /swapfile ]]; then
        install -m 0600 /dev/null /swapfile
        fallocate -l 2G /swapfile
        mkswap /swapfile
    fi
    swapon /swapfile
    grep -Eq '^/swapfile[[:space:]]' /etc/fstab ||
        printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
fi

echo "Verify a new SSH key login as $deploy_user before running: bash bootstrap.sh $deploy_user --harden-ssh"
