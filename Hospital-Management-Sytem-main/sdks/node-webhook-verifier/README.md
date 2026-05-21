# @meridian/webhook-verifier

[![npm](https://img.shields.io/badge/npm-%40meridian%2Fwebhook--verifier-CB3837?logo=npm)](https://www.npmjs.com/package/@meridian/webhook-verifier)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Single-import HMAC verification for Meridian HMS outbound FHIR webhooks. Drop into Express in under 5 minutes — zero dependencies (uses Node's built-in `crypto`).

## Install

```bash
npm install @meridian/webhook-verifier
# or
yarn add @meridian/webhook-verifier
```

## Quickstart — Express middleware

```js
import express from "express";
import meridian from "@meridian/webhook-verifier";

const app = express();
app.post(
  "/webhooks/meridian",
  express.raw({ type: "application/json" }),
  meridian.express({ secretEnv: "MERIDIAN_WEBHOOK_SECRET" }),
  (req, res) => {
    console.log("Event:", req.meridian.event);
    console.log("FHIR:", req.meridian.resource.resourceType);
    res.json({ ok: true });
  }
);
app.listen(3000);
```

## Quickstart — manual

```js
import { verifySignature } from "@meridian/webhook-verifier";

app.post("/webhooks/meridian", express.raw({ type: "application/json" }), (req, res) => {
  const sig = req.headers["x-fhir-signature"];
  if (!verifySignature(process.env.MERIDIAN_WEBHOOK_SECRET, req.body, sig)) {
    return res.status(401).end();
  }
  const payload = JSON.parse(req.body.toString());
  // …
  res.json({ ok: true });
});
```

## API

```ts
verifySignature(secret: string, body: Buffer | string, receivedSig: string): boolean
computeSignature(secret: string, body: Buffer | string): string
express(opts?: { secretEnv?: string; secret?: string; header?: string }): RequestHandler
```

## Security

- HMAC-SHA256 with `crypto.timingSafeEqual` constant-time comparison
- Secret is hashed once with SHA-256 before being used as the HMAC key — matches Meridian server signing
- Rejects empty / malformed signatures explicitly (returns `false`, never throws)

## License

MIT
