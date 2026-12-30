# Cloud Deployment & Persistence Guide

> **Virtual-world integration status:** Second Life and OpenSimulator compatibility development has halted. Deployment instructions mentioning those integrations remain as reference for existing users and forks under the [MIT license](LICENSE). Hosting the application does not imply ongoing virtual-world compatibility support.

This guide covers deploying the agent to a VPS so it runs 24/7. The recommended approach is **containerized** — the agent runs inside a Podman or Docker container, making updates, rollbacks, and clean restarts a matter of three commands. Your personal data and config live on the host and survive every rebuild.

If you are already running the agent directly on a VPS (via systemd + venv), see the [Migrating from a Direct Install](#migrating-from-a-direct-install) section.

---

## Why Containerize?

| Concern | Direct install | Containerized |
|---|---|---|
| Python version conflicts | Risk | Isolated — always uses exactly the right version |
| Dependency drift after `git pull` | `pip install -r requirements.txt` may break | `compose build` rebuilds cleanly every time |
| Rollback | Hard | Tag images, `podman compose up` with old tag |
| System Python pollution | Possible | Zero — nothing touches the host |
| Update workflow | Several steps | `git pull && compose build && compose up -d` |

Your `data/` directory and `.env` are **never inside the container image** — they are bind-mounted from the host. A full rebuild leaves your memory, config, and conversation history completely untouched.

---

## What You'll Need

- A VPS running **Fedora/RHEL/Rocky** (Podman) or **Ubuntu/Debian** (Docker)
- A public IP address or domain name
- SSH access
- Your API key(s) and Discord bot token (if applicable)

Minimum VPS specs: 1 vCPU, 1 GB RAM, 10 GB disk. ChromaDB's ONNX embedding model requires ~200 MB of RAM at idle.

---

## Step 1 — Install the Container Runtime

### Podman (Fedora / RHEL / Rocky / AlmaLinux)

Podman ships by default on Fedora and most RHEL-family systems.

```bash
# Verify Podman is installed
podman --version

# Install podman-compose if not already present
sudo dnf install podman-compose -y

# Firewall
sudo firewall-cmd --permanent --add-service=http
sudo firewall-cmd --permanent --add-service=https
sudo firewall-cmd --reload

# SELinux — allows Nginx to proxy to the container
sudo setsebool -P httpd_can_network_connect 1
```

### Docker (Ubuntu / Debian)

```bash
# Install Docker (official script — see docs.docker.com for manual install)
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER   # allow running docker without sudo (re-login required)
newgrp docker                   # apply group change in current shell

# Firewall
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

---

## Step 2 — Clone and Configure

```bash
git clone https://github.com/pablo0713-glitch/OpenPalAI.git
cd OpenPalAI
```

Create your `.env` file. The easiest way is to run the setup wizard — but since the wizard requires the agent to be running, do a minimal `.env` first:

```bash
cp .env.example .env    # if the example exists, otherwise create from scratch
nano .env
```

Choose a provider and supply its credentials if required. Local Ollama and LM Studio need a reachable model endpoint. Inside a container, localhost refers to the container itself. Set a dedicated `DEBUG_OWNER_TOKEN` for archive inspection and owner operations. Use a separate random `SL_BRIDGE_SECRET` if the bridge is exposed. Keep both values private.

The supplied Compose file mounts `.env` as a single file. Tools that replace it atomically can fail with a busy mount. If a mode or wizard save fails, edit the host file and recreate the container. Check the effective setting after restart.

---

## Step 3 — Build the Container

The repository uses `Containerfile`. For Docker Compose or a provider that expects `Dockerfile`, create `compose.override.yml` in the checkout with the following build configuration. Keep it alongside `compose.yml` when rebuilding.

```yaml
services:
  openpalai:
    build:
      context: .
      dockerfile: Containerfile
```

```bash
# Podman
podman compose build

# Docker
docker compose build
```

This step:
1. Pulls `python:3.12-slim`
2. Installs `libgomp1` (required by ChromaDB's ONNX runtime)
3. Installs all Python dependencies from `requirements.txt`
4. Copies the source code

The `data/` directory and `.env` are **excluded** from the image (see `.containerignore`). They are mounted at runtime.

> **First build takes 3–5 minutes** depending on your VPS network speed — mostly downloading Python packages. Subsequent builds that only change source files take under 30 seconds because the dependency layer is cached.

---

## Step 4 — Start the Agent

```bash
# Podman
podman compose up -d

# Docker
docker compose up -d
```

The agent starts on `127.0.0.1:8080`. On first boot:

- `data/` is created automatically if it doesn't exist
- ChromaDB downloads its ONNX embedding model (~80 MB) — one-time only, cached in `data/.cache/`
- For remote setup, run `ssh -N -L 18080:127.0.0.1:8080 your-user@your-server` on your computer. While connected, open `http://127.0.0.1:18080/setup`, `/command` or `/memory` on that local port.

Check that it's running:

```bash
podman compose logs -f      # Podman — follow logs
docker compose logs -f      # Docker — follow logs
```

You should see `Uvicorn running on http://0.0.0.0:8080`.

---

## Step 5 — HTTPS with Nginx

Compose publishes port 8080 on the host loopback interface. If you only need Community Center and Discord, use the SSH tunnel above and skip public proxying. For the optional Second Life bridge, expose only its HTTPS endpoints. Keep setup, prompts, chat, uploads and Memory private. The owner token protects selected operations and cannot secure the whole site.

### Install Nginx and Certbot

**Fedora/RHEL:**
```bash
sudo dnf install nginx certbot python3-certbot-nginx -y
sudo systemctl enable --now nginx
```

**Ubuntu/Debian:**
```bash
sudo apt install nginx certbot python3-certbot-nginx -y
sudo systemctl enable --now nginx
```

### Create the Nginx config

Create `/etc/nginx/conf.d/openpalai.conf`:

```nginx
server {
    listen 80;
    server_name your-domain-or-ip.nip.io;

    location / { return 404; }

    location ~ ^/sl/(message|sensor|voice)$ {
        limit_except POST { deny all; }
        proxy_pass http://127.0.0.1:8080;
        proxy_set_header Host $host;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;

        # Long timeouts for LLM inference — do not reduce these.
        proxy_read_timeout    300s;
        proxy_connect_timeout 300s;
        proxy_send_timeout    300s;
    }
}
```

> **No domain?** Use `nip.io` — if your VPS IP is `1.2.3.4`, your domain is `1.2.3.4.nip.io`. Free, instant, no DNS setup required.

```bash
sudo nginx -t && sudo systemctl reload nginx
```

### Obtain an SSL certificate

```bash
sudo certbot --nginx -d your-domain-or-ip.nip.io
```

Enable HTTP-to-HTTPS redirection. Verify renewal with `sudo certbot renew --dry-run`. Check that `/memory`, the legacy `/debug` path and its API routes, `/setup` and `/command` return 404 on the public HTTPS host before sharing its address.

### Set the bridge URL in `.env`

```bash
# In your .env file on the VPS
SL_BRIDGE_URL=https://your-domain-or-ip.nip.io
```

This tells the setup wizard to generate LSL/Lua scripts with the correct server address.

---

## Step 6 — Run as a Persistent System Service

The container should restart automatically after reboots. Create a systemd service that manages it.

### Podman — rootless systemd service

Create `/etc/systemd/system/openpalai.service`:

```ini
[Unit]
Description=OpenPalAI AI Companion Agent (Podman)
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/home/your-user/OpenPalAI
ExecStart=/usr/bin/podman compose up
ExecStop=/usr/bin/podman compose down
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

### Docker — systemd service

Create `/etc/systemd/system/openpalai.service`:

```ini
[Unit]
Description=OpenPalAI AI Companion Agent (Docker)
Wants=network-online.target docker.service
After=network-online.target docker.service

[Service]
Type=simple
User=your-user
WorkingDirectory=/home/your-user/OpenPalAI
ExecStart=/usr/bin/docker compose up
ExecStop=/usr/bin/docker compose down
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

### Enable and start

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now openpalai
sudo systemctl status openpalai
```

---

## Updating the Agent

Before upgrading, make a [stopped backup](#data--backups). Check that your checkout is on the intended branch.

```bash
cd ~/OpenPalAI
git pull --ff-only
podman compose build    # or: docker compose build
podman compose up -d    # or: docker compose up -d
```

The mounted data survives recreation. Startup can migrate the SQLite schema. Review the logs and confirm recent history and linked accounts before resuming use.

> If the update adds new Python dependencies (visible in `CHANGELOG.md`), `compose build` handles them automatically — no manual `pip install` needed.

---

## Automatic Update Notifications

A daily timer checks whether new commits are available on `main` and logs the result. It does not update automatically — you decide when to pull.

### Set up the timer

**Service file** — `/etc/systemd/system/openpalai-update-check.service`:

```ini
[Unit]
Description=OpenPalAI Update Check

[Service]
Type=oneshot
User=your-user
WorkingDirectory=/home/your-user/OpenPalAI
ExecStart=/home/your-user/OpenPalAI/scripts/check_updates.sh
StandardOutput=journal
StandardError=journal
```

**Timer file** — `/etc/systemd/system/openpalai-update-check.timer`:

```ini
[Unit]
Description=Check for OpenPalAI updates daily

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
```

**Enable:**
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now openpalai-update-check.timer
```

**Check the log:**
```bash
journalctl -u openpalai-update-check -n 20
```

Example output when an update is available:
```
======================================
  UPDATE AVAILABLE — 3 new commit(s)
======================================
  Local:  a1b2c3d
  Remote: f4e5d6c

  To update (Podman):
    cd /home/your-user/OpenPalAI
    git pull --ff-only
    podman compose build
    podman compose up -d
======================================
```

### Optional: Discord webhook notification

Open `scripts/check_updates.sh` and uncomment the Discord webhook block near the bottom. Set your webhook URL there or export `DISCORD_WEBHOOK_URL` in the service environment. The webhook URL is never committed to the repo.

---

## Migrating from a Direct Install

If you are already running the agent via a plain systemd service (venv + `python main.py`):

```bash
# 1. Stop and disable the old service
sudo systemctl stop openpalai
sudo systemctl disable openpalai

# 2. Your data/ and .env are already in place — nothing moves.
#    The container will mount them from the same location.

# 3. Install compose support if not already present
#    Fedora / RHEL / Rocky:
sudo dnf install podman-compose -y
#    Ubuntu / Debian:
#    sudo apt install docker-compose-plugin -y
#    (docker-compose-plugin provides the 'docker compose' subcommand)

# Then build and start the container
cd ~/OpenPalAI
git pull                        # get Containerfile and compose.yml
podman compose build            # or: docker compose build
podman compose up -d            # or: docker compose up -d

# 4. Set up the new systemd service (see Step 6 above)

# 5. Verify
podman compose logs -f
```

Keep the old environment and a pre-migration backup until you have checked the new installation.

---

## Data & Backups

The default Compose mounts keep `data/` and `.env` on the host. Include the entire data tree so that SQLite files, Markdown, removal fingerprints, notes, vectors and all three person maps stay together. Include custom paths separately if you changed the mounts. Protect backups as credentials and private conversation records. Reset Memory cannot erase external copies.

For [companion initiative](INITIATIVE.md), protect `initiative.json` inside that directory. It contains private activity and encrypted return keys. Legacy backups may contain plaintext keys. Follow [identity backup and recovery](INITIATIVE.md#lake-identity-backup-and-recovery) before migration or restore. Run only one scheduler against a data directory. Before restoring a backup, stop the original server. Check Activity and the remote visit before resuming any interrupted action. A restored schedule may initiate public visits or posts.

The archive below includes the default `data/local.initiative-key` if present. Anyone with that archive can recover the identities. Keep a separate protected copy of the matching key. If you use `OPENPALAI_INITIATIVE_KEY_FILE` outside the archived tree, back it up separately and restore it at the configured path inside the server environment before starting the replacement.

Stop the service that owns the data before copying. If systemd manages it, use `sudo systemctl stop openpalai` and restart it with systemd afterward. For standalone Podman Compose, run the following in the checkout. Docker users can substitute `docker compose`.

```bash
umask 077
backup="$HOME/openpalai-$(date +%Y%m%d-%H%M%S).tar.gz"
podman compose stop
tar -czf "$backup" data/ .env
tar -tzf "$backup" > /dev/null
podman compose start
```

Check for errors before relying on the archive. Copy it to protected storage outside the server. On a replacement host, restore into a fresh checkout with the service stopped. Review the archive paths first and extract only a trusted backup. Replace the example filename with the actual path.

```bash
git clone https://github.com/pablo0713-glitch/OpenPalAI.git
cd OpenPalAI
backup="$HOME/openpalai-YYYYMMDD-HHMMSS.tar.gz"
tar -tzf "$backup"
tar -xzf "$backup"
podman compose build
podman compose up -d
```

Verify the selected companion, account links and private history through the SSH tunnel. Avoid running two instances with the same bridge credentials.

---

## Troubleshooting

| Issue | Signature | Fix |
|---|---|---|
| **Container won't start** | `podman compose up` exits immediately | Run `podman compose logs` to see the error. Most common: `.env` missing or malformed. |
| **Service fails with `status=217/USER`** | `systemctl status openpalai` shows `(code=exited, status=217/USER)` | The `User=your-user` placeholder in the service file was not replaced. Edit `/etc/systemd/system/openpalai.service`, replace every instance of `your-user` with your actual Linux username (`whoami`), then run `sudo systemctl daemon-reload && sudo systemctl restart openpalai`. |
| **Service file parse warnings** | `journalctl` shows `Assignment outside of section` or `Missing '='` on line 1 or 2 | The service file has content (a comment, blank line, or stray text) before the `[Unit]` header. The file must begin with `[Unit]` on the very first line — nothing before it. Edit the file and remove any leading lines. |
| **SELinux blocks volume mount** | Container starts but `data/` is empty or read-only; `journalctl` shows AVC denials | Volume labels in `compose.yml` already include `:Z`. If still failing: `sudo chcon -Rt svirt_sandbox_file_t data/` |
| **Port 8080 not reachable** | `curl http://localhost:8080` times out | Check `podman compose ps` — container must be running. Check `compose.yml` — port must be `127.0.0.1:8080:8080` for the private setup above. |
| **ChromaDB fails to start** | Log: `OSError: libgomp.so.1: cannot open shared object file` | Containerfile already installs `libgomp1`. If you modified the base image, re-add it. |
| **ONNX model re-downloads every rebuild** | Slow first start after each `compose build` | `data/.cache/` volume mount handles this. Verify `./data/.cache:/root/.cache:Z` is in `compose.yml`. |
| **SELinux blocking Nginx proxy** | Nginx log: `(13: Permission denied) while connecting to upstream` | `sudo setsebool -P httpd_can_network_connect 1` |
| **Nginx 60s timeout** | SL replies: `Something went sideways` after exactly 60 seconds | Nginx default read timeout is 60s. Verify `proxy_read_timeout 300s` is in your `openpalai.conf` location block. |
| **Image upload returns HTML / JSON parse error** | Community Center says `JSON.parse` or browser network tab shows 413 | Nginx default body size is too small for generated images. Add `client_max_body_size 6m;` to the server block and reload Nginx. |
| **Lua script hitting wrong URL** | SL replies fail instantly; server logs show no incoming request | Your viewer's `automation.lua` has an old `SERVER_URL`. Update it to match the VPS HTTPS address. |
| **Update check timer never fires** | `journalctl -u openpalai-update-check` is empty | Run `sudo systemctl list-timers openpalai-update-check` — check `NEXT` column. Run the service manually: `sudo systemctl start openpalai-update-check`. |
| **`compose build` fails on pip install** | Network error during `pip install` | Transient VPS network issue. Re-run `compose build` — packages already downloaded in a partial layer may still be cached. |
