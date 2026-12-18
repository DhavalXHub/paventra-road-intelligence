/** Session-expiry rules shared by the API client (kept free of browser/Vite globals so they are unit-testable). */

export const SESSION_EXPIRED_EVENT = 'paventra:session-expired';

// Requests that are *expected* to answer 401 for bad credentials must not end a session.
const CREDENTIAL_ENDPOINTS = ['/auth/login', '/auth/register', '/auth/google'];

interface RejectedRequest {
  status?: number;
  url?: string;
  /** Whether the request carried an Authorization header. */
  sentToken: boolean;
}

/**
 * A 401 on a request that carried a token means the session is no longer valid (expired token, revoked
 * account, or an API restarted with a different signing key). A 401 from a sign-in attempt is just a
 * wrong password, and a 401 on an anonymous request is a normal "please sign in" answer.
 */
export function endsSession({ status, url = '', sentToken }: RejectedRequest): boolean {
  if (status !== 401 || !sentToken) return false;
  return !CREDENTIAL_ENDPOINTS.some((p) => url.startsWith(p));
}
