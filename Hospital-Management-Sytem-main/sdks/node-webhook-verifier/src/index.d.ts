// Type definitions for @meridian/webhook-verifier 1.0.0

import type { RequestHandler } from "express";

export class MeridianSignatureError extends Error {}

export function computeSignature(secret: string, body: Buffer | string): string;
export function verifySignature(secret: string, body: Buffer | string, receivedSig: string): boolean;

export interface ExpressMiddlewareOptions {
  /** Env var name holding the partner secret. Default: MERIDIAN_WEBHOOK_SECRET */
  secretEnv?: string;
  /** Direct secret value — overrides secretEnv when provided. */
  secret?: string;
  /** Header name for the HMAC signature (case-insensitive). Default: x-fhir-signature */
  header?: string;
}

export function express(opts?: ExpressMiddlewareOptions): RequestHandler;

declare global {
  namespace Express {
    interface Request {
      meridian?: {
        payload: Record<string, unknown>;
        event: string;
        resource: Record<string, unknown>;
      };
    }
  }
}
