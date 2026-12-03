#!/usr/bin/env bash
set -euo pipefail
umask 077

root=/opt/rogue-trader
archive=$1
revision=$2
domain=$3
backup=$4
expected_hash=$5
allow_empty=$6
if [[ ! $revision =~ ^[0-9a-f]{40}$ || ! $domain =~ ^[a-z0-9][a-z0-9.-]*\.[a-z][a-z0-9-]*$ ]]; then
    echo 'Invalid revision or domain.' >&2
    exit 2
fi
if [[ ! -f $root/.env || $(stat -c %a "$root/.env") != 600 ]]; then
    echo "Create $root/.env with mode 600 before deploying." >&2
    exit 2
fi

exec 9>"$root/deploy.lock"
flock -n 9 || { echo 'Another deployment is running.' >&2; exit 1; }
release=$(mktemp -d "$root/releases/$revision.XXXXXX")
trap 'echo "Release files: $release" >&2' EXIT
tar -xf "$archive" -C "$release"
printf '%s\n' "$revision" > "$release/revision"

compose_at() {
    local path=$1
    shift
    PORTAL_IMAGE="rogue-trader-portal:server-$(<"$path/revision")" \
        docker compose -p rogue-trader --env-file "$root/.env" \
        -f "$path/compose.yaml" -f "$path/compose.server.yaml" --profile server "$@"
}

compose_at "$release" config --format json | python3 -c '
import json
import sys

services = json.load(sys.stdin)["services"]
env = services["portal"]["environment"]
domain = sys.argv[1]
if (
    services["caddy"]["environment"]["DOMAIN"] != domain
    or env["PUBLIC_BASE_URL"].rstrip("/") != f"https://{domain}"
    or domain not in {host.strip() for host in env["DJANGO_ALLOWED_HOSTS"].split(",")}
    or env["DJANGO_DEBUG"].lower() != "false"
):
    sys.exit("Set DOMAIN, PUBLIC_BASE_URL, DJANGO_ALLOWED_HOSTS and DJANGO_DEBUG in .env.")
' "$domain"

current=
if [[ -L $root/current ]]; then
    current=$(readlink -f "$root/current")
    if [[ -n $backup || $allow_empty == yes ]]; then
        echo 'A release is already active. Initialisation options are first-deploy only.' >&2
        exit 2
    fi
elif [[ -z $backup && $allow_empty != yes ]]; then
    echo 'Supply a verified local backup for the first deployment, or explicitly initialise an empty portal.' >&2
    exit 2
fi

compose_at "$release" build portal
compose_at "$release" run --rm --no-deps -T portal python manage.py check
compose_at "$release" run --rm --no-deps -T caddy caddy validate --config /etc/caddy/Caddyfile

if [[ -n $current ]]; then
    # Freeze writes before the snapshot. Migration only runs after this succeeds.
    compose_at "$current" stop backup portal
    if ! compose_at "$current" run --rm --no-deps -T portal sh -ec \
        'python manage.py backup_db --backup-dir "$1"; sha256sum "$1"/db-*.sqlite3' \
        backup "/data/release-backups/$(basename "$release")" |
        tee "$release/predeploy-backup.log"; then
        compose_at "$current" up -d --no-build portal backup
        exit 1
    fi
elif [[ -n $backup ]]; then
    [[ $expected_hash =~ ^[0-9a-f]{64}$ ]]
    compose_at "$release" run --rm --no-deps -T portal python \
        -c "$(<"$release/scripts/server/restore-backup.py")" "$expected_hash" < "$backup"
fi

compose_at "$release" up -d --no-build --wait --wait-timeout 120
if ! curl --fail --silent --show-error --retry 8 --retry-delay 3 --retry-all-errors \
    --max-time 10 --resolve "$domain:443:127.0.0.1" "https://$domain/healthz/"; then
    compose_at "$release" logs --tail 50 portal caddy >&2
    exit 1
fi

ln -s "$release" "$release/current-link"
mv -Tf "$release/current-link" "$root/current"
rm -f -- "$archive"
if [[ -n $backup ]]; then
    rm -f -- "$backup"
fi
printf '\nDeployment verified: %s (%s)\n' "$domain" "$revision"
