import type { UserRole } from '../../types';

export const ROLE_DEFAULT_ROUTES: Record<UserRole, string> = {
  coordinator: '/coordinator',
  admin: '/coordinator',
  repair_team: '/team/jobs',
  citizen: '/my-reports',
};

/** True when `path` is `base` itself or inside it (`/team` matches `/team/jobs`, never `/teammates`). */
function isWithin(path: string, base: string): boolean {
  if (!path.startsWith(base)) return false;
  const next = path.charAt(base.length);
  return next === '' || next === '/' || next === '?' || next === '#';
}

/** Only same-origin absolute paths are acceptable redirect targets (`//host` and `http://...` are not). */
function isLocalPath(path: string): boolean {
  return path.startsWith('/') && !path.startsWith('//') && !path.includes('\\');
}

/**
 * Returns the verified, role-authorized destination path.
 * Ensures coordinators go directly to coordinator routes, repair teams go to team routes,
 * and citizens go to citizen routes, preventing cross-role route trapping or stale fromPath hijacking.
 */
export function getAuthorizedRedirect(
  role: string | null | undefined,
  fromPath?: string | null
): string {
  const normRole = (role || 'citizen').toLowerCase() as UserRole;
  const defaultRoute = ROLE_DEFAULT_ROUTES[normRole] || '/my-reports';

  if (!fromPath || !isLocalPath(fromPath) || fromPath === '/login' || fromPath === '/register' || fromPath === '/') {
    return defaultRoute;
  }

  // Validate fromPath authorization based on user role
  if (normRole === 'coordinator' || normRole === 'admin') {
    // Coordinators can deep-link into coordinator routes
    if (isWithin(fromPath, '/coordinator')) {
      return fromPath;
    }
    // If fromPath was a citizen page (e.g. /my-reports, /report), always send coordinator to their dashboard!
    return defaultRoute;
  }

  if (normRole === 'repair_team') {
    if (isWithin(fromPath, '/team')) {
      return fromPath;
    }
    return defaultRoute;
  }

  // Citizens can never deep-link into /coordinator or /team
  if (isWithin(fromPath, '/coordinator') || isWithin(fromPath, '/team')) {
    return defaultRoute;
  }

  // Valid citizen/public paths (e.g. /my-reports, /track, /report)
  return fromPath;
}
