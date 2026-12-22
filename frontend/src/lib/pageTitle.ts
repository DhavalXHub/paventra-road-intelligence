export const SITE_NAME = 'Paventra';

const EXACT: Record<string, string> = {
  '/': 'Report road damage and follow the repair',
  '/report': 'Report road damage',
  '/track': 'Track a report',
  '/my-reports': 'My reports',
  '/team/jobs': 'Repair jobs',
  '/login': 'Sign in',
  '/register': 'Create an account',
  '/how-it-works': 'How it works',
  '/road-intelligence': 'What it does',
  '/lifecycle': 'Report lifecycle',
  '/privacy': 'Privacy and data',
  '/coordinator': 'Dashboard',
  '/coordinator/reports': 'Reports',
  '/coordinator/inspections': 'Video inspections',
  '/coordinator/map': 'Map',
  '/coordinator/teams': 'Repair teams',
  '/coordinator/analytics': 'Analytics',
  '/coordinator/copilot': 'Copilot',
  '/coordinator/admin': 'Administration',
  '/coordinator/notifications': 'Notifications',
};

/** The page name for a URL path, or null when the path is not a known page. */
export function pageNameForPath(pathname: string): string | null {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname;
  if (EXACT[path]) return EXACT[path];
  if (/^\/track\/[^/]+$/.test(path)) return `Report ${decodeURIComponent(path.split('/')[2])}`;
  if (/^\/coordinator\/reports\/[^/]+$/.test(path)) return 'Report details';
  return null;
}

/** Text for the browser tab: "<page> · Paventra". Unknown paths are shown as a missing page. */
export function titleForPath(pathname: string): string {
  const name = pageNameForPath(pathname) ?? 'Page not found';
  return `${name} · ${SITE_NAME}`;
}
