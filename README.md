# Smart Project Vault — Community Edition

A free, local-first Windows desktop app that keeps track of your software and creative projects, remembers where you
left off, and backs them up **encrypted** to **your own** Cloudflare R2 account.

> The interface is available in **English** (default) and **Turkish**; switch in **Settings → Language / Dil**.
> Documentation is available in English and [Turkish](README_TR.md).

## Why use it

- **See all projects in one place.** Point it at a folder; every subfolder becomes a project with size and file statistics.
- **Pick up where you left off.** Each project keeps tasks, sessions, decisions, failed attempts and a "next step".
- **Honest progress.** Development, verified and readiness percentages are shown separately. An AI agent claiming
  "verified" does not count as verification.
- **Switch between coding agents.** Open Claude Code, Codex CLI or OpenCode in the project folder with a short, ready-made
  continuation prompt (agents are installed separately).
- **Your cloud, your keys.** Backups are encrypted with [Restic](https://restic.net/) before upload. There is no vendor
  server and no telemetry.
- **Guard rails.** You see exactly which files are included, backups are verified against that list, and uploads stop at
  the capacity limit you set.

## Features

| Area | What is included |
|---|---|
| Projects | Folder scan and inventory, Project Radar, explainable priority scores, project memory, tasks and issues |
| Agents | Launchers for Claude Code / Codex CLI / OpenCode, continuation prompts, command-line recorder (`spv_cli.py`) |
| MCP | 8 tools over stdio; one-click registration for Claude Code and Codex CLI |
| Backup | Selection profiles A/B/C/D, preview with reasons, approval before scheduling, daily / weekdays / weekly schedule |
| Restore | Restore into an empty folder with `restic --verify`; SHA-256 comparison when the local manifest is available |
| Capacity | User-defined warning and hard limits, R2 usage measurement |
| Devices | Encrypted project-memory sync between your computers through your own archive |
| Languages | English and Turkish interface; your own project names and records are never translated |

## Requirements

- Windows 10 or 11
- Python 3.10 or newer with Tkinter (tested with 3.12)
- For cloud backup: a Cloudflare account with an R2 bucket and an R2 API token (R2 pricing and free tier are
  Cloudflare's; costs are yours)

The app works without any cloud account for project tracking.

## Quick start

1. Download and extract the ZIP (or clone the repository).
2. Run `KURULUM.bat` (setup). It creates a local `.venv`, installs dependencies, downloads the official Restic 0.20.0
   binary (SHA-256 checked) and opens the first-run wizard.
3. In the wizard choose your project root folder (or load the fictional sample projects). Cloud settings are optional.
4. Start with `BASLAT.bat`; close with `KAPAT.bat`.

Full guide: [docs/INSTALL_AND_USAGE.md](docs/INSTALL_AND_USAGE.md)

## Known limitations

- Windows only.
- A language change takes effect after restarting the app. Entries already written (memory records, generated notes,
  sample tasks) stay in the language they were written in.
- The project protocol document, the agent instruction template, some file names (`KURULUM.bat` = setup,
  `BASLAT.bat` = start, `KAPAT.bat` = close) and a few messages of the optional integration hooks are Turkish.
- Cloud connection supports Cloudflare R2 only.
- Nothing is ever deleted from the archive: there is no retention or pruning. Capacity management warns and blocks.
- Automatic backup needs an approved plan and the Windows scheduled task, and runs only while you are signed in.
- Automatic memory sync runs only while the app is open. Project **files** are not synced; restore them when needed.
- The Telegram and "ARYA" voice-assistant pieces are **optional integration hooks for separate applications that are not
  included**. They do nothing on their own.
- Secret-looking files (`.env`, `*.pem`, `*.key`, …) are excluded by file-name pattern only. Check the preview before the
  first backup. See [SECURITY.md](SECURITY.md).
- No code signing; no automatic updates.

## Your data

State, settings and project memory live in `%LOCALAPPDATA%\SmartProjectVaultCommunity`. Cloud credentials are encrypted
with Windows DPAPI for your user account. **If you lose the archive password, your backups cannot be opened.**

## License

MIT — see [LICENSE](LICENSE). Third-party components keep their own licenses: boto3 (Apache-2.0),
pywin32 (PSF-style), truststore (MIT), MCP Python SDK (MIT, optional), Restic (BSD-2-Clause, downloaded separately).
