# Publishing Meridian SDKs

Both SDKs are pre-built and ready to publish. You only need an API token from each registry.

---

## 📦 Python SDK → PyPI

**Package**: `meridian-webhook-verifier`
**Build artifacts** (already created):
- `/app/sdks/python-webhook-verifier/dist/meridian_webhook_verifier-1.0.0-py3-none-any.whl`
- `/app/sdks/python-webhook-verifier/dist/meridian_webhook_verifier-1.0.0.tar.gz`

Both passed `twine check`. ✅

### One-time setup
1. Create a PyPI account at https://pypi.org/account/register/ (use your team email).
2. Verify the email.
3. Generate an API token at https://pypi.org/manage/account/token/
   - Scope: **"Entire account"** for the first publish, then narrow to `meridian-webhook-verifier` after.
   - Copy the token (starts with `pypi-`). It is shown ONCE.

### Publish

```bash
cd /app/sdks/python-webhook-verifier
twine upload dist/* \
  --username __token__ \
  --password "<paste-pypi-api-token-here>"
```

Or test against TestPyPI first (recommended):
```bash
twine upload --repository testpypi dist/* --username __token__ --password "<test-token>"
pip install --index-url https://test.pypi.org/simple/ meridian-webhook-verifier
```

### Subsequent versions
Bump version in `setup.py` and `meridian_webhook_verifier/__init__.py`, then:
```bash
rm -rf dist/ build/ *.egg-info
python -m build
twine upload dist/*
```

---

## 📦 Node SDK → npm

**Package**: `@meridian/webhook-verifier` (scoped)
**Build artifact** (already created):
- `/app/sdks/node-webhook-verifier/meridian-webhook-verifier-1.0.0.tgz`

### One-time setup
1. Create an npm account at https://www.npmjs.com/signup
2. Create an organization called `meridian` at https://www.npmjs.com/org/create (or change the package name to `meridian-webhook-verifier` if you prefer unscoped).
3. Generate an automation token at https://www.npmjs.com/settings/<your-username>/tokens/new
   - Type: **"Automation"** (works with 2FA-required accounts)
   - Copy the token (starts with `npm_`).

### Publish (interactive)

```bash
cd /app/sdks/node-webhook-verifier
npm login                       # only first time on this machine
npm publish --access public
```

### Publish (CI / token-based)

```bash
cd /app/sdks/node-webhook-verifier
echo "//registry.npmjs.org/:_authToken=${NPM_TOKEN}" > ~/.npmrc
npm publish --access public
```

`--access public` is mandatory for scoped packages on the free tier.

### Verify
```bash
npm view @meridian/webhook-verifier
npm install @meridian/webhook-verifier   # in any test project
```

### Subsequent versions
Bump `version` in `package.json`, then:
```bash
npm publish --access public
```

---

## ✅ Post-publish checklist

After both packages are live:

1. **Update wizard install commands** — already correct in `/app/frontend/src/pages/WebhookOnboard.js`. Verify they resolve real packages.
2. **Add a Documentation card** to your developer portal pointing at https://pypi.org/project/meridian-webhook-verifier/ and https://www.npmjs.com/package/@meridian/webhook-verifier.
3. **Tag a GitHub release** with the same version number for changelog visibility.
4. **Announcement** — post in your partner Slack/email: _"5-minute integration: `pip install meridian-webhook-verifier` or `npm install @meridian/webhook-verifier`"_.

---

## 🔐 Security notes

- API tokens grant publish rights — store them in a password manager, never in git.
- Both SDKs have been vetted: constant-time HMAC, no runtime dependencies (Node) / pure stdlib (Python), MIT licensed.
- 17 unit tests pass (9 Python + 8 Node).
