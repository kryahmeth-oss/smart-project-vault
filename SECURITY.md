# Security

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting ("Security" tab → "Report a vulnerability"). Do not open a public
issue, and never attach real credentials, archive passwords or private project files.

## Model and limits

- Backups are encrypted by Restic with your archive password. Without it they cannot be recovered.
- R2 keys and the archive password are stored with Windows DPAPI for the current user. Any program running as that user
  can potentially decrypt them. Use an R2 token limited to a single bucket.
- For scanned project folders, files named `.env`, `*.env.*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `*id_rsa`,
  `*id_ed25519`, `*credentials.json`, `*secrets.json` and `*settings.dpapi` are excluded. This is name matching only: a
  secret inside any other file **is** backed up.
- Extra sources you add manually (single files or folders outside the project root) are backed up as selected; the
  secret-name exclusions are **not** applied to them. Review the preview.
- Project memory (tasks, notes, folder paths, device names) is synced inside the encrypted archive. Redaction of secrets
  in free-text notes is best effort; do not record secrets there.
- Anyone with the archive password and keys can read and write the archive, including project memory that other
  computers will merge. Share it only between your own computers.
- Restic is downloaded from its official GitHub release and checked against a pinned SHA-256.
