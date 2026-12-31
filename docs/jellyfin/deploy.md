# Jellyfin stack deploy

Jellyfin runs as a **separate** Compose project on **CT 104** (`jellyfin-docker`,
`<jellyfin-host>`), not inside `docker-compose.yaml` and not on CT 100. The native CT 101
guest was destroyed 2026-09-29 after soak.

## First-time setup

```bash
cp jellyfin/.env.example jellyfin/.env
# Set JELLYFIN_ADMIN_PASSWORD / JELLYFIN_LOCAL_ADMIN_PASSWORD,
# LDAP_JELLYFIN_BIND_TOKEN (same as identity/.env)
# JELLYFIN_PUBLISHED_SERVER_URL=https://jellyfin.<domain>
# LOCAL_DOCKER_IP=<jellyfin-host>

./deploy.sh jellyfin identity adguard
```

`identity` renders Caddy with `reverse_proxy <jellyfin-host>:8096`. `adguard` keeps
`jellyfin.<lan-domain>` → `<arrstack-host>` (TLS still terminates on CT 100).

### GPU (CT 104)

On pve, CT 104 has Quick Sync (sole holder):

```
dev0: /dev/dri/renderD128,gid=10000
```

Restart CT 104 once after changing the device line.

`encoding.xml` on the CT 104 config volume (`/arrstack/jellyfin/config/encoding.xml`)
sets `HardwareAccelerationType` to `vaapi`, turns tone mapping on, and hardware-decodes
H.264, HEVC, MPEG-2, VC-1, VP8, and VP9. Bootstrap also sets `EnableThrottling` and
`EnableSegmentDeletion` so HLS transcodes do not fill the 32G LXC rootfs. A cron on pve
deletes leftover transcode files older than 3 hours. `/dev/dri` is already passed into the
container. Jellyfin reads encoding.xml at startup, so a restart is required before
transcodes use the iGPU or the new throttle settings. Dolby Vision Profile 5 has no HDR10 base layer; Quick Sync cannot tone-map it.
Sonarr `WEB-2160p` and Radarr `UHD Bluray + WEB` score TRaSH **DV (w/o HDR fallback)**
at `-10000` so those releases are not grabbed.

### Migration history

CT 101 (native LXC at `<legacy-jellyfin-host>`) was destroyed 2026-09-29. Rollback is no longer
possible. The copy procedure is kept in [docs/runbooks/jellyfin-migrate.md](../runbooks/jellyfin-migrate.md).

## What `./deploy.sh jellyfin` does

1. Validates `docker compose config` locally.
2. rsyncs `jellyfin/` to `/mnt/config/jellyfin` on the config share.
3. Creates `/arrstack/jellyfin/config` on the CT 104 LXC SSD.
4. `docker compose up -d` on **CT 104** (`JELLYFIN_CTID=104`).
5. Installs and enables `jellyfin-compose.service` so Compose starts after Docker on boot.
6. Runs `scripts/bootstrap/jellyfin.py` — plugin catalogs, installs, LDAP config, and
   encoding throttle/segment deletion.

Image is `jellyfin/jellyfin:12.4` (official). The compose file preserves the linuxserver
volume layout (`/config` + `/config/data`) so bootstrap and the migrate tar mapping stay the same.

## Declarative config

| Path | Applied by |
| --- | --- |
| `jellyfin/bootstrap.yml` | `scripts/bootstrap/jellyfin.py` |
| `jellyfin/branding.xml` | ElegantFin custom CSS (`branding.xml` on the config volume) |
| `jellyfin/plugin-config/*.xml` | Plugin settings under `config/data/plugins/configurations/` |
| `jellyfin/ldap-auth.xml.tmpl` | same (bind token from `identity/.env`) |

Plugins for 12.x: Fanart, File Transformation, Intro Skipper, Media Bar, LDAP-Auth.
Ratings stays omitted until a 12.x ABI build is published (current catalog is still 10.11).

LDAP binds to Authentik's outpost at `<arrstack-host>:3389` (published from CT 100). Keep one
local admin account as break-glass (not in `jellyfin_users`).

## URLs

| Audience | URL |
| --- | --- |
| LAN (household) | `https://jellyfin.<lan-domain>` → Caddy on `.201` → CT 104 `.204` |
| Remote / apps | `https://jellyfin.<domain>` (Pangolin → CT 104 `.204`) |
| Direct HTTP on CT 104 | `http://<jellyfin-host>:8096` |

Pangolin SSO stays **off** for Jellyfin (native apps cannot complete browser SSO).

## Keep running across arrstack restarts

Jellyfin no longer lives on CT 100, so arrstack `restart_no_sudo.sh` image prunes cannot
delete its image. Leave CT 104 up independently.

CT 104 `restart: unless-stopped` is not enough if Docker cannot restore the container
(for example a full rootfs). `jellyfin-compose.service` runs `docker compose up -d` after
`docker.service` and `network-online.target`.

## Health paging

CT 100 monocker/vmalert cannot see CT 104 Docker. `./deploy.sh pve` installs:

- `guest-disk-alert.sh` — Discord when CT 100 or CT 104 `df /` ≥ 85%
- `jellyfin-health-alert.sh` — Discord when the Jellyfin container is missing, unhealthy,
  or `http://<jellyfin-host>:8096/health` is not 200
