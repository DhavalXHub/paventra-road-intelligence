/**
 * Turn an API error into a short, human-readable message.
 *
 * FastAPI returns `detail` as a string for our own HTTPException errors but as an *array* of
 * `{ loc, msg }` objects for request-validation failures (HTTP 422). Rendering that array in JSX throws
 * ("Objects are not valid as a React child"), so every error display goes through this function.
 */
export function apiErrorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } } | null | undefined)?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail
      .map((d) => {
        if (typeof d === 'string') return d;
        const msg = (d as { msg?: unknown })?.msg;
        if (typeof msg !== 'string') return '';
        const loc = (d as { loc?: unknown[] }).loc;
        const field = Array.isArray(loc) ? String(loc[loc.length - 1] ?? '') : '';
        return field && field !== 'body' ? `${field}: ${msg}` : msg;
      })
      .filter(Boolean);
    if (parts.length) return parts.join('; ');
  }
  return fallback;
}
