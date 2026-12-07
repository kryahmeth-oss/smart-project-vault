# Contributing

Issues and pull requests are welcome, in English or Turkish.

- Keep changes small and focused; describe what you changed and how you checked it.
- Never include real project data, credentials, tokens, databases or personal paths. Use fictional examples.
- Try the app with a throwaway data folder so your own records are not touched:
  `set SPV_COMMUNITY_STATE_DIR=%TEMP%\spv-dev` then `python spv_app.py`
- Smoke check all screens: `python spv_app.py --selftest` (with the same variable set).
- For backup code, test against a local Restic repository, not a real cloud bucket.
- Report anything security related privately (see [SECURITY.md](SECURITY.md)).

Interface texts are written in Turkish in the code and mapped to English in `spv/en.json`: wrap new texts with
`tr()` / `trf()` from `spv/i18n.py` and add the English entry. Never translate user data.

The repository does not yet contain an automated test suite.
