"use strict";

const crypto = require("node:crypto");

/**
 * @meridian/webhook-verifier — HMAC verification SDK for Meridian HMS webhooks.
 */

class MeridianSignatureError extends Error {
  constructor(message) {
    super(message);
    this.name = "MeridianSignatureError";
  }
}

/** Derive the HMAC key from the partner secret (SHA-256(secret) as hex). */
function keyFromSecret(secret) {
  if (typeof secret !== "string" || secret.length === 0) {
    throw new MeridianSignatureError("secret must be a non-empty string");
  }
  return crypto.createHash("sha256").update(secret).digest("hex");
}

/** Compute the hex SHA-256 HMAC of `body` using `secret`. */
function computeSignature(secret, body) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(body);
  return crypto.createHmac("sha256", keyFromSecret(secret)).update(buf).digest("hex");
}

/**
 * Verify the `X-FHIR-Signature` header against the request body.
 * Uses constant-time comparison. Returns false on any malformed input — never throws.
 */
function verifySignature(secret, body, receivedSig) {
  if (typeof receivedSig !== "string" || receivedSig.length === 0) return false;
  let expected;
  try {
    expected = computeSignature(secret, body);
  } catch {
    return false;
  }
  if (expected.length !== receivedSig.length) return false;
  try {
    return crypto.timingSafeEqual(Buffer.from(expected, "hex"), Buffer.from(receivedSig, "hex"));
  } catch {
    return false;
  }
}

/**
 * Express middleware factory. Verifies signature, parses JSON, exposes parsed
 * body on `req.meridian.payload`. Rejects with 401 on invalid signature.
 *
 *   const meridian = require("@meridian/webhook-verifier");
 *   app.post("/webhooks/meridian",
 *     express.raw({ type: "application/json" }),
 *     meridian.express({ secretEnv: "MERIDIAN_WEBHOOK_SECRET" }),
 *     (req, res) => { console.log(req.meridian.payload.event); res.json({ ok: true }); }
 *   );
 */
function expressMiddleware(opts = {}) {
  const { secretEnv = "MERIDIAN_WEBHOOK_SECRET", header = "x-fhir-signature" } = opts;
  const secret = opts.secret || process.env[secretEnv];
  if (!secret) {
    throw new MeridianSignatureError(`env var ${secretEnv} not set and no secret provided`);
  }
  return function meridianWebhookMiddleware(req, res, next) {
    const raw = req.body;
    if (!Buffer.isBuffer(raw)) {
      return res.status(400).json({
        error: "Body must be raw Buffer. Use express.raw({ type: 'application/json' }) before this middleware.",
      });
    }
    const sig = req.headers[header.toLowerCase()] || "";
    if (!verifySignature(secret, raw, sig)) {
      return res.status(401).json({ error: "Invalid Meridian webhook signature" });
    }
    let payload;
    try {
      payload = JSON.parse(raw.toString("utf8"));
    } catch {
      return res.status(400).json({ error: "Invalid JSON body" });
    }
    req.meridian = { payload, event: payload.event, resource: payload.resource };
    next();
  };
}

module.exports = {
  verifySignature,
  computeSignature,
  express: expressMiddleware,
  MeridianSignatureError,
};
module.exports.default = module.exports;
