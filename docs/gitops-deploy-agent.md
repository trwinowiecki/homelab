# Deploy agent (CT 105) — finish by hand

Ansible creates the guest and installs `homelab-deploy`. Three one-time steps
are still manual so keys never land in git.

## 1. Let CT 105 SSH to pve (restricted key)

The agent deploys by SSHing to pve as root and running `pct` / `rsync`. Generate
a key **inside** the CT, then allow it on pve only from that CT's IP.

AdGuard pins CT 105 via `adguard/dhcp-leases.yaml` (`SITE_DEPLOYER_IP`, example
`192.168.1.205`) on `./deploy.sh adguard`. Renew or reboot the CT after that
deploy so the reserved address is live before you lock `from=` below.

```bash
# On pve — learn the CT address (should match SITE_DEPLOYER_IP after lease renew)
pct exec 105 -- hostname -I

# Inside CT 105 — create a deploy key (no passphrase)
pct exec 105 -- bash -lc '
  set -euo pipefail
  mkdir -p /root/.ssh && chmod 700 /root/.ssh
  if [[ ! -f /root/.ssh/id_ed25519 ]]; then
    ssh-keygen -t ed25519 -N "" -f /root/.ssh/id_ed25519 -C deployer@ct105
  fi
  cat /root/.ssh/id_ed25519.pub
'
```

On pve, append that public key to `/root/.ssh/authorized_keys` with a `from=`
restriction (replace the IP and the key material):

```text
from="192.168.1.205" ssh-ed25519 AAAA... deployer@ct105
```

Also seed known_hosts inside the CT so the first deploy does not hang:

```bash
pct exec 105 -- bash -lc 'ssh-keyscan -H 192.168.1.200 >> /root/.ssh/known_hosts'
```

Quick check:

```bash
pct exec 105 -- ssh -o BatchMode=yes root@192.168.1.200 'hostname'
```

## 2. GitHub token for deploy-now polling

Only needed if you want the GitHub Actions **deploy-now** button. The nightly
2am timer does not use it.

1. GitHub → Settings → Developer settings → Fine-grained personal access tokens
   → Generate.
2. Resource owner: your user. Repository access: only `homelab`.
3. Permissions: **Deployments: Read and write**. Nothing else.
4. Install into the CT (paste the token; do not echo it into shell history):

```bash
pct exec 105 -- bash -lc '
  install -m 0600 /dev/null /etc/homelab/github-token
  cat > /etc/homelab/github-token
'
# paste token, Ctrl-D
pct exec 105 -- bash -lc 'printf "trwinowiecki/homelab\n" > /etc/homelab/github-repo'
```

The poller systemd unit reads `GITHUB_TOKEN_FILE=/etc/homelab/github-token` and
`GITHUB_REPOSITORY` from the unit environment (set by Ansible to
`trwinowiecki/homelab`). Restart after writing the token:

```bash
pct exec 105 -- systemctl restart homelab-deploy-poller.timer
pct exec 105 -- systemctl start homelab-deploy-poller.service
```

## 3. Commit signature check

`homelab-deploy` refuses to deploy an unsigned `main`. Two signature forms:

| How `main` got the commit | What verifies it |
| --- | --- |
| Squash merge / Renovate / GitHub UI | GPG **web-flow** key (`https://github.com/web-flow.gpg`) — Ansible installs `gnupg` and imports this |
| Local signed push | SSH key in `infra/roles/deployer/files/allowed_signers` (already seeded from `https://github.com/trwinowiecki.keys`) |

Workstation signing (for non-squash pushes):

```bash
git config --global gpg.format ssh
git config --global user.signingkey ~/.ssh/id_ed25519.pub
git config --global commit.gpgsign true
# Upload the same public key on GitHub as a Signing Key.
```

After editing `allowed_signers` or the deployer role:

```bash
cd infra && ansible-playbook site.yml --tags deployer
# or one-shot:
pct push 105 infra/roles/deployer/files/allowed_signers /etc/homelab/allowed_signers
```

The agent sets `SKIP_LOCAL_COMPOSE_CONFIG=1` (no Docker daemon on CT 105).
`deploy.sh` still runs `docker compose config` on the target guests via `pct`.

**Do not** re-enable a working agent against an old `main` before the sync PR
merges — the first successful run with no `deployed.sha` deploys every auto
target from whatever `main` currently is.

## Smoke test

```bash
pct exec 105 -- homelab-deploy --dry-run
pct exec 105 -- homelab-deploy --now   # only after signers + pve SSH work + sync merged
```

Nightly timer: `systemctl list-timers homelab-deploy*` inside CT 105.
Manual from GitHub: Actions → **deploy-now**.
