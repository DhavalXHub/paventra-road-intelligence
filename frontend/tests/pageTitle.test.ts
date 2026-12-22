import { test } from 'node:test';
import assert from 'node:assert/strict';
import { titleForPath, pageNameForPath } from '../src/lib/pageTitle.ts';

test('every known page has its own title', () => {
  const paths = ['/', '/report', '/track', '/my-reports', '/team/jobs', '/login', '/register', '/how-it-works',
    '/road-intelligence', '/lifecycle', '/privacy', '/coordinator', '/coordinator/reports', '/coordinator/map',
    '/coordinator/analytics', '/coordinator/copilot', '/coordinator/admin'];
  const titles = paths.map(titleForPath);
  assert.equal(new Set(titles).size, paths.length, 'titles must be unique per page');
  for (const t of titles) assert.ok(t.endsWith(' · Paventra'), t);
});

test('a trailing slash does not change the title', () => {
  assert.equal(titleForPath('/report/'), titleForPath('/report'));
});

test('tracking and report-detail routes carry their identifier or a fixed name', () => {
  assert.equal(titleForPath('/track/PAV-ABCD1234'), 'Report PAV-ABCD1234 · Paventra');
  assert.equal(titleForPath('/coordinator/reports/3f2a'), 'Report details · Paventra');
});

test('unknown paths are described as a missing page', () => {
  assert.equal(pageNameForPath('/nope'), null);
  assert.equal(titleForPath('/nope'), 'Page not found · Paventra');
});
