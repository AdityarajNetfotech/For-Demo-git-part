"use strict";

const test = require("node:test");
const assert = require("node:assert");
const crypto = require("node:crypto");

const { verifySignature, computeSignature, MeridianSignatureError } = require("../src/index");

const SECRET = "whsec_test_partner_secret_12345";
const BODY = Buffer.from('{"event":"patient.created","resource":{"resourceType":"Patient","id":"P1"}}');

function expected(body) {
  const key = crypto.createHash("sha256").update(SECRET).digest("hex");
  return crypto.createHmac("sha256", key).update(body).digest("hex");
}

test("computeSignature matches Meridian format", () => {
  assert.strictEqual(computeSignature(SECRET, BODY), expected(BODY));
});

test("verifySignature accepts valid", () => {
  const sig = computeSignature(SECRET, BODY);
  assert.strictEqual(verifySignature(SECRET, BODY, sig), true);
});

test("verifySignature rejects tampered body", () => {
  const sig = computeSignature(SECRET, BODY);
  assert.strictEqual(verifySignature(SECRET, Buffer.concat([BODY, Buffer.from("x")]), sig), false);
});

test("verifySignature rejects wrong secret", () => {
  const sig = computeSignature(SECRET, BODY);
  assert.strictEqual(verifySignature("whsec_other", BODY, sig), false);
});

test("verifySignature rejects empty / non-string sig", () => {
  assert.strictEqual(verifySignature(SECRET, BODY, ""), false);
  assert.strictEqual(verifySignature(SECRET, BODY, null), false);
  assert.strictEqual(verifySignature(SECRET, BODY, undefined), false);
});

test("verifySignature rejects malformed hex", () => {
  assert.strictEqual(verifySignature(SECRET, BODY, "zzz"), false);
});

test("computeSignature accepts string body", () => {
  assert.strictEqual(computeSignature(SECRET, BODY.toString()), computeSignature(SECRET, BODY));
});

test("empty secret throws", () => {
  assert.throws(() => computeSignature("", BODY), MeridianSignatureError);
});
