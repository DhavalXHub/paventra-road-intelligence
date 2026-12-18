/**
 * Safe number and metric formatting utilities for Paventra Analytics.
 * Handles null, undefined, NaN, and non-finite values safely without crashing.
 */

export function formatNumber(
  value: number | null | undefined,
  digits = 2,
  fallback = '—'
): string {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return fallback;
  }
  return value.toFixed(digits);
}

export function formatInteger(
  value: number | null | undefined,
  fallback = '—'
): string {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return fallback;
  }
  return Math.round(value).toLocaleString();
}

export function formatPercent(
  value: number | null | undefined,
  digits = 1,
  fallback = '—'
): string {
  if (value === null || value === undefined || typeof value !== 'number' || !Number.isFinite(value)) {
    return fallback;
  }
  return `${value.toFixed(digits)}%`;
}
