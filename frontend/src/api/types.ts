// Wire types for the Phase 1A API. Timestamps are ISO-8601 UTC strings and are
// localized only at render time. Decimals (none in 1A) will be strings too.

export type Role = "admin" | "member";

export interface User {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  active: boolean;
  created_at: string;
}

export interface ApiToken {
  id: string;
  name: string;
  /** ["*"] is full access; see TOKEN_ACCESS for the narrower sets (1F). */
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface ApiTokenCreated {
  token: ApiToken;
  plaintext: string;
}

export type HealthStatus = "ok" | "degraded" | "failed";

/** One check of /health. Pages read a named check; the shell shows only the overall word. */
export interface HealthCheck {
  status: HealthStatus;
  /** One line a person can read beside the status; null when there is nothing to say. */
  summary?: string | null;
  detail?: Record<string, unknown> | null;
}

export interface Health {
  status: HealthStatus;
  // Build identity, sent on the authenticated branch only, and absent from an
  // older API. `is_dev` is decided by the server rather than by comparing against
  // the "dev" / "unknown" sentinels here, which would spread one concept across
  // the Makefile, the Dockerfile and this file.
  version?: string;
  commit?: string;
  is_dev?: boolean;
  built_at?: string;
  /** How a phone at home reaches the web app, when that is known. */
  server_address?: string;
  // The navigation sections whose migrations the database has applied (S4, D11),
  // on the authenticated branch only. They add to the Phase 1–2 defaults.
  features?: string[];
  // Per-check details arrive only when authenticated. The shell shows only the
  // overall word; a page that depends on one subsystem reads its check by name
  // (Receipts reads `model_server`, 1.5).
  checks?: Record<string, HealthCheck | undefined>;
  [key: string]: unknown;
}

export interface ListResponse<T> {
  items: T[];
}

export interface ErrorEnvelope {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
  };
}
