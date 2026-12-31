# Deploy agent (CT 105)

Ansible creates the guest, installs `homelab-deploy`, generates the deploy SSH
key, seeds `known_hosts`, and authorizes that key on pve and CT 103 with
`from=<CT 105 IP>`. Remaining manual work is listed below.

Decrypt site secrets and render inventory before the playbook so the role can
read `SITE_DEPLOYER_IP`, `SITE_PVE_HOST`, and `SITE_NEWT_IP`:

```bash
./scripts/secrets.sh decrypt
python3 scripts/render_site_templates.py
cd infra && ansible-playbook site.yml --tags deployer
```

AdGuard pins CT 105 via `adguard/dhcp-leases.yaml` (`SITE_DEPLOYER_IP`) on
`./deploy.sh adguard`. Renew or reboot the CT after that deploy so the reserved
address matches the `from=` restriction.

## What Ansible does

- Creates CT 105 if it is missing (needs a `debian-13-standard` template on pve).
- Installs git, openssh-client, curl, jq, python3, ca-certificates, rsync, gnupg,
  age, and sops.
- Imports the GitHub web-flow GPG key used by squash merges.
- Installs `/usr/local/sbin/homelab-deploy` (also linked in `/usr/local/bin`) and
  systemd timers. Units set
  `PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin` so `sops`
  is found.
- Clones a full (not shallow) copy of `main` into `/opt/homelab`.
- Creates `/root/.ssh/id_ed25519` inside the CT if needed.
- Adds pve (and Newt, when `SITE_NEWT_IP` is set) to the CT `known_hosts`.
- Appends the CT public key to pve `/root/.ssh/authorized_keys` and CT 103
  `/root/.ssh/authorized_keys` as `from="<SITE_DEPLOYER_IP>"`.

`pct exec` PATH does not include `/usr/local/sbin`. Use the full path or the
`/usr/local/bin` symlink:

```bash
pct exec 105 -- /usr/local/sbin/homelab-deploy --dry-run
pct exec 105 -- homelab-deploy --dry-run
```

The agent sets `SKIP_LOCAL_COMPOSE_CONFIG=1` (no Docker daemon on CT 105).
`deploy.sh` still runs `docker compose config` on the target guests via `pct`.

## Auto vs manual deploy targets

The agent deploys `identity`, `arrstack`, `obsv`, `jellyfin`, and `pangolin/site`.
Identity runs before arrstack/obsv so OIDC overlay files exist before those
stacks merge them into `.env`. If identity is in the plan, arrstack and obsv are
added after it.

These stay manual (DNS blip / host packages):

```bash
./deploy.sh pve
./deploy.sh adguard
```

## 1. GitHub token for deploy-now polling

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

Optional Discord notices: install a webhook URL at
`/etc/homelab/discord-webhook` (mode 0600). Missing file is ignored.

## 2. Commit signature check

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

The first successful run with no `deployed.sha` deploys every auto target from
whatever `main` currently is.

## 3. If SSH trust was skipped

The role needs decrypted `secrets/site.env` for `SITE_DEPLOYER_IP`. If that file
was missing, finish trust by hand. Print the key Ansible created:

```bash
pct exec 105 -- cat /root/.ssh/id_ed25519.pub
```

On pve and CT 103, append:

```text
from="192.168.1.205" ssh-ed25519 AAAA... deployer@ct105
```

Replace the example IP with `SITE_DEPLOYER_IP`. Then:

```bash
pct exec 105 -- ssh -o BatchMode=yes root@<pve-host> 'hostname'
pct exec 105 -- ssh -o BatchMode=yes root@<newt-host> 'hostname'
```

`pangolin/site` deploy fails with permission denied until CT 103 accepts the key.

## Smoke test

```bash
pct exec 105 -- /usr/local/sbin/homelab-deploy --dry-run
pct exec 105 -- /usr/local/sbin/homelab-deploy --now   # only after pve SSH works
```

Nightly timer: `systemctl list-timers homelab-deploy*` inside CT 105.
Manual from GitHub: Actions → **deploy-now**.

Age key rotation: replace `/etc/homelab/age.key` (Ansible pushes
`.age/deployer.key` from the control machine) and update SOPS recipients. See
[secrets-rotation.md](secrets-rotation.md).
