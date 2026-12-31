# Infrastructure (Ansible)

Host substrate for Proxmox, TrueNAS, the Pangolin VPS, and the **CT 105 deploy agent**.
Application deploys stay in `./deploy.sh` — do not rewrite Compose/bootstrap as Ansible roles.

```bash
nix develop
# Decrypt + render inventory from secrets/site.env (not the example 203.0.113.10 IP)
./scripts/secrets.sh decrypt
python3 scripts/render_site_templates.py
cd infra
ansible-playbook site.yml --tags deployer          # CT 105 via pct on pve only
# ansible-playbook site.yml --tags pangolin        # VPS baseline (real SITE_PANGOLIN_VPS_IP)
# ansible-playbook site.yml                        # everything — needs pve, truenas, VPS reachable
```

`infra/inventory.ini` is gitignored and rendered from `inventory.ini.tmpl`. The old
`203.0.113.10` address was only an RFC 5737 example placeholder.

| Role | Purpose |
| --- | --- |
| `pve_mounts` | CIFS/NFS fstab entries (creds in `/etc/pve/priv/metrion-cifs.creds`) |
| `lxc_guests` | Inventory/check for CTs 100–105 |
| `lxc_docker` | Docker-in-LXC on arrstack/newt/jellyfin/deployer |
| `adguard_install` | Ensure AdGuard binary exists (filters via `./deploy.sh adguard`) |
| `restic_repo` | restic package + password file reminder |
| `truenas_shares` | Pointer to midclt snapshot script |
| `pangolin_vps` | Swap, sshd, Docker baseline |
| `deployer` | CT 105 + `homelab-deploy` (02:00 timer, `--now`, GitHub Deployment poller) |

The deployer role generates the CT 105 SSH key, seeds `known_hosts`, and
authorizes that key on pve and CT 103. Remaining manual work (GitHub
deployments token, optional Discord webhook) is in
[docs/gitops-deploy-agent.md](../docs/gitops-deploy-agent.md). Then:

```bash
pct exec 105 -- /usr/local/sbin/homelab-deploy --dry-run
pct exec 105 -- /usr/local/sbin/homelab-deploy --now arrstack
```

From GitHub: Actions → **deploy-now**.
