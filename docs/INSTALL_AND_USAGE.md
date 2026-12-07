# Installation and usage

The interface starts in English. To use Turkish, choose **Settings → Language / Dil → Türkçe → Save**, then close and
reopen the app (the setup wizard and the command-line tools follow the same setting).

## Install

1. Install Python 3.12 if needed: `winget install Python.Python.3.12`
2. Extract the package to a folder you will keep (moving it later requires re-creating the shortcut, the scheduled task
   and the MCP registration).
3. Run `KURULUM.bat`.
   - If the Restic download fails (proxy/offline), download `restic_0.20.0_windows_amd64.zip` from
     <https://github.com/restic/restic/releases/tag/v0.20.0> and extract the `.exe` into a `restic` folder next to
     `spv_app.py`.
4. Optional: `MASAUSTU_KISAYOLU.bat` creates a desktop shortcut.

## First-run wizard

1. Name of this computer.
2. Project root folder (each subfolder becomes a project) and/or fictional sample projects.
3. Restic path (filled automatically).
4. Cloud backup: "Not now", "Create a NEW encrypted archive in an empty bucket" (first computer) or
   "Connect to my EXISTING archive" (join from another computer).

### Cloudflare R2

Create a bucket and an R2 API token with object read/write access to that bucket. Enter the S3 endpoint
(`https://<account-id>.r2.cloudflarestorage.com`, without a trailing slash), bucket name, access key, secret key and an
archive password of at least 12 characters. Keep the password somewhere outside the computer.

## Daily use

| Screen | Use |
|---|---|
| Home | Overview, suggestions, deadlines |
| Project Radar / Priorities | All projects; why one ranks higher |
| Project Memory | "Where did I leave off", continuation prompt |
| Agents | Open Claude Code / Codex CLI / OpenCode in the project folder |
| Settings | Re-scan the project root, load samples, edit connection, language |

Double-click a project to edit importance, urgency, deadline, tasks, issues and sources.

## Backups

1. **Backup plan**: "New draft from suggestion", select projects, apply A (minimum), B (recommended working copy),
   C (full archive) or D (excluded).
2. **Selection preview**: check which files are included and why.
3. "Approve draft" to approve.
4. **Back up / Restore**: "Measure R2 usage", then "Encrypted backup (R2)".
5. **Schedule**: choose daily, weekdays or weekly and a time, enable, then "Create / update Windows task". Repeat the
   last step whenever you change the frequency or time.

Dependency folders (`node_modules`, `.venv`, …) are excluded in every profile.

## Capacity

**Capacity**: set the warning limit, hard limit and free-tier marker in GB (defaults 8 / 9 / 10). If your Cloudflare
account has other buckets, add them so they count. An upload is not started when the conservative estimate reaches the
hard limit.

## Restore and second computer

- Same computer: **Back up / Restore** → "List snapshots" → restore into an **empty** folder.
- New computer: install, choose "Connect to my EXISTING archive" with the same R2 details and password, then
  **Devices and sync** → "List archive" → restore, and "Choose local folder" to link the restored folder.

Project memory reaches the other computer only after "Sync now" (or with automatic sync enabled while the app runs).

## Agents, MCP and command line

- `SPV_MCP_BAGLA.bat` installs the `mcp` package and registers `smart_project_vault_community` with Claude Code and/or
  Codex CLI.
- `python spv_cli.py --help` records tasks, checkpoints and sessions. See
  [SPV_PROJECT_PROTOCOL_V1.md](../SPV_PROJECT_PROTOCOL_V1.md) (Turkish).
  `SPV_KAYIT_TALIMATI_SABLONU.md` is a template to append to agent instructions.

## Optional integrations

`ARYA_BAGLA.bat` and `AJAN_BAGLA.bat` patch two specific separate applications (a voice assistant and an agent center
with a Telegram bot) that are **not part of this project**. They refuse to change files that do not match the expected
structure. `spv_bridge.py ask` (JSON on stdin) is the entry point if you want to build your own integration.

## Uninstall

1. **Schedule** → "Remove Windows task".
2. `claude mcp remove --scope user smart_project_vault_community` / `codex mcp remove smart_project_vault_community`
3. Delete the desktop shortcut and the program folder.
4. Delete `%LOCALAPPDATA%\SmartProjectVaultCommunity` only if you no longer need the local memory and saved connection.

The cloud archive is not touched; delete it in Cloudflare if you want to.
