# Persistent Sandboxes

Use sandboxes to test long-running memory behavior without touching live `data/` or `.env`.

## Linux / Fedora / VPS Container Sandbox

This mirrors the hosted Fedora Podman deployment while keeping state in `.sandbox/linux/`.

**Before first launch**, create `.sandbox/linux/.env` with test-only settings. If that file is missing, the helper copies an existing repository `.env`, which can activate real bot tokens or hosted providers. It can also copy library modules into an empty sandbox library. Review them before connecting to a model. Use the container's default data paths and bind the application inside the container to `0.0.0.0:8080`. Compose publishes it on host loopback port 18080 by default.

```bash
chmod +x scripts/sandbox-linux.sh
./scripts/sandbox-linux.sh up
```

Open:

```text
http://127.0.0.1:18080/command
```

Useful commands:

```bash
./scripts/sandbox-linux.sh logs
./scripts/sandbox-linux.sh ps
./scripts/sandbox-linux.sh down
```

State lives at:

```text
.sandbox/linux/.env
.sandbox/linux/data/
.sandbox/linux/cache/
```

For Docker, the helper passes `-f compose.sandbox.yml` explicitly. If the builder expects `Dockerfile`, change the sandbox service’s `build: .` locally to `build: {context: ., dockerfile: Containerfile}` before running the command below.

```bash
ENGINE=docker ./scripts/sandbox-linux.sh up
```

To use another port:

```bash
SANDBOX_BIND=127.0.0.1:18081 ./scripts/sandbox-linux.sh up
```

## Windows Local Sandbox

The Windows helper can also copy the repository `.env` on first creation. Prepare `.sandbox/windows/.env` with test credentials first.

This validates the Windows local-venv installation path while keeping state in `.sandbox/windows/`.

Run from PowerShell:

```powershell
.\scripts\sandbox-windows.ps1 up
```

Open:

```text
http://127.0.0.1:18080/command
```

Run the install smoke test inside the Windows sandbox:

```powershell
.\scripts\sandbox-windows.ps1 check
```

State lives at:

```text
.sandbox\windows\.env
.sandbox\windows\data\
.sandbox\windows\.venv\
```

Use a different port:

```powershell
.\scripts\sandbox-windows.ps1 up -Port 18081
```

## What Is Isolated

- Explicit `MEMORY_DIR`, `NOTES_DIR` and `LIBRARY_DIR` values override the data root. Check all three before testing reset.
- `OPENPALAI_DATA_DIR` redirects `agent_config.json`, identity files, person map, notes, memory, and library modules.
- `OPENPALAI_ENV_FILE` redirects the setup wizard's `.env` reads/writes.
- Linux container sandbox bind-mounts `.sandbox/linux/data` to `/app/data`.
- Windows sandbox sets `MEMORY_DIR`, `NOTES_DIR`, and `LIBRARY_DIR` to `.sandbox/windows/data/...`.

## Pull Live VPS Data Into a Sandbox

Use synthetic data for routine checks. For a consistent copy, pause remote writes or pull from a stopped snapshot. Keep all three person maps with the archive. Check the destination and back up existing sandbox state before importing.

### Linux / Fedora

Requires `rsync` and SSH access to the VPS:

```bash
REMOTE=user@155.138.223.115 \
REMOTE_PATH=/path/to/companion-agent \
./scripts/pull-live-data.sh
```

This copies remote `data/` into `.sandbox/linux/data/` and leaves `.env`, ChromaDB vectors, and cache out by default. Chroma will rebuild locally from `sessions.db`.

Optional:

```bash
INCLUDE_ENV=1 ./scripts/pull-live-data.sh      # also copy remote .env
INCLUDE_CHROMA=1 ./scripts/pull-live-data.sh   # also copy Chroma/cache
TARGET=./.sandbox/repro ./scripts/pull-live-data.sh
```

### Windows

Requires Windows OpenSSH client and `tar`:

```powershell
.\scripts\pull-live-data-windows.ps1 `
  -Remote user@155.138.223.115 `
  -RemotePath /path/to/companion-agent
```

Optional:

```powershell
.\scripts\pull-live-data-windows.ps1 -Remote user@host -RemotePath /srv/openpalai -IncludeEnv
.\scripts\pull-live-data-windows.ps1 -Remote user@host -RemotePath /srv/openpalai -IncludeChroma
```

After pulling, start the sandbox normally:

```bash
./scripts/sandbox-linux.sh up
```

```powershell
.\scripts\sandbox-windows.ps1 up
```

## Memory Compatibility Checks

From the repository root with project dependencies installed, run the following checks before importing any personal data.

```bash
python -m unittest discover -s tests
python -m scripts.replay_memory
python -m scripts.check_memory_session
```

The [replay](MEMORY_REPLAY.md) needs Git history containing `33dca69`. The [session check](MEMORY_SYSTEM.md#m5b-sandbox-verification) starts three Python processes with temporary storage and scripted replies. Neither command needs provider credentials. To evaluate only the final address question with a local model, add `--ollama MODEL_NAME` to the session check. This requires a running local Ollama server and an installed model.

For longer tests, set a dedicated `DEBUG_OWNER_TOKEN` in the sandbox environment and restart. Confirm that the memory, notes and library directories point inside the sandbox. Open **Memory → Memory Pipeline**.

- Select the companion and person, then review **Owner accounts** before testing linked private conversations.
- Open **Unscored** to check for deferred scoring. **Pending notes** can remain queued until a count, age or priority condition is met. A processed turn can legitimately produce no note.
- Select a reply to see the peak chat input. A tilde indicates an estimate. Enter the model's actual window capacity to see a percentage.
- Inspect the selected person's `MEMORY.md` preview and the dated audit under `data/notes/{agent_id}/{person}/`. Archived source rows and current notes can differ after corrections.
- Keep copied conversations private. A sandbox connected to a hosted model can transmit imported data. Reset Memory clears every companion in the configured directories. Verify paths before testing a wipe.
