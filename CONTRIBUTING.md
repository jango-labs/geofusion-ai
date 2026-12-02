# Contributing to GeoFusion AI

Thank you for your interest. GeoFusion AI is an independent Jango Labs project maintained by one person, so response times vary.

1. Open an issue before a large change, so we can agree on the approach first.
2. Run the checks before opening a pull request: `cd backend && uv sync && PYTHONPATH=. .venv/bin/python -m pytest tests -q` and `cd web && npm ci && npm run typecheck && npm run build`. All must pass.
3. Add data only from sources whose licence allows redistribution, and record source URL, licence and retrieval time in the pack manifest.
4. Never label cached, historical or simulated data as live. Keep the Live / Cached / Historical / Simulated / Forecast / Unavailable states honest.
5. Analysis must stay deterministic; the model may only choose an approved workflow and explain results with citations.
6. Never commit secrets, `.env` files, personal data or database files. If you expose a key by accident, revoke it first; deleting the file is not enough.

By contributing you agree that your contribution is licensed under the repository's license (see [LICENSE](LICENSE)).
