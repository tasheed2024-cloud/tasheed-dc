## Task: Open site at GitHub Pages subpath (/tasheed-dc/)

### Plan (high level)
- Fix Flask URL generation & redirects to respect a subpath base.
- Remove hardcoded leading-slash links in templates (e.g. `/status/...`) or make them use `url_for` / `full_path` helper.
- Ensure SocketIO and fetch endpoints work behind a subpath.

### Steps
1. Inspect Flask app for any fixed redirects/links or config missing for subpath.
2. Add configuration for base path (e.g. `SCRIPT_NAME`/`APPLICATION_ROOT` support).
3. Add `url_for` compatibility for subpath by using `APPLICATION_ROOT` and/or `ProxyFix`.
4. Replace template hardcoded `href="/status/..."`, `fetch('/api/...')`, and JS `href = '/upload?...'` with prefix-aware URLs.
5. Test locally by setting base path (env var) and verifying navigation + file serving.
6. Provide run/deploy instructions for GitHub Pages (or the hosting platform) to ensure correct entry route.

