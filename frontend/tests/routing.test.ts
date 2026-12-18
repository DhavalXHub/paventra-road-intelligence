// Run with: npm test   (Node's built-in test runner; no extra dependency)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { getAuthorizedRedirect, ROLE_DEFAULT_ROUTES } from '../src/features/auth/routing.ts';

test('every role has a landing page', () => {
  assert.deepEqual(ROLE_DEFAULT_ROUTES, {
    coordinator: '/coordinator',
    admin: '/coordinator',
    repair_team: '/team/jobs',
    citizen: '/my-reports',
  });
});

test('no previous location sends each role to its own landing page', () => {
  for (const [role, route] of Object.entries(ROLE_DEFAULT_ROUTES)) {
    assert.equal(getAuthorizedRedirect(role), route);
    assert.equal(getAuthorizedRedirect(role, null), route);
    assert.equal(getAuthorizedRedirect(role, '/login'), route);
    assert.equal(getAuthorizedRedirect(role, '/register'), route);
    assert.equal(getAuthorizedRedirect(role, '/'), route);
  }
});

test('unknown or missing roles are treated as citizens', () => {
  assert.equal(getAuthorizedRedirect(undefined), '/my-reports');
  assert.equal(getAuthorizedRedirect(null), '/my-reports');
  assert.equal(getAuthorizedRedirect('wizard'), '/my-reports');
  assert.equal(getAuthorizedRedirect('COORDINATOR'), '/coordinator');
});

test('coordinators may deep-link only inside /coordinator', () => {
  assert.equal(getAuthorizedRedirect('coordinator', '/coordinator/reports/abc'), '/coordinator/reports/abc');
  assert.equal(getAuthorizedRedirect('admin', '/coordinator/map?x=1'), '/coordinator/map?x=1');
  assert.equal(getAuthorizedRedirect('coordinator', '/my-reports'), '/coordinator');
  assert.equal(getAuthorizedRedirect('coordinator', '/team/jobs'), '/coordinator');
});

test('repair teams may deep-link only inside /team', () => {
  assert.equal(getAuthorizedRedirect('repair_team', '/team/jobs'), '/team/jobs');
  assert.equal(getAuthorizedRedirect('repair_team', '/coordinator/reports'), '/team/jobs');
  assert.equal(getAuthorizedRedirect('repair_team', '/my-reports'), '/team/jobs');
});

test('citizens can never be sent into staff areas', () => {
  assert.equal(getAuthorizedRedirect('citizen', '/coordinator'), '/my-reports');
  assert.equal(getAuthorizedRedirect('citizen', '/coordinator/analytics'), '/my-reports');
  assert.equal(getAuthorizedRedirect('citizen', '/team/jobs'), '/my-reports');
  assert.equal(getAuthorizedRedirect('citizen', '/track/PAV-ABCD1234'), '/track/PAV-ABCD1234');
  assert.equal(getAuthorizedRedirect('citizen', '/report'), '/report');
});

test('path prefixes must match a whole segment', () => {
  assert.equal(getAuthorizedRedirect('coordinator', '/coordinatorx'), '/coordinator');
  assert.equal(getAuthorizedRedirect('repair_team', '/teammates'), '/team/jobs');
  assert.equal(getAuthorizedRedirect('citizen', '/team'), '/my-reports');
  assert.equal(getAuthorizedRedirect('citizen', '/teamwork'), '/teamwork');
});

test('redirect targets must be same-origin absolute paths', () => {
  for (const role of ['citizen', 'coordinator', 'repair_team']) {
    const home = ROLE_DEFAULT_ROUTES[role as keyof typeof ROLE_DEFAULT_ROUTES];
    assert.equal(getAuthorizedRedirect(role, '//evil.example/x'), home);
    assert.equal(getAuthorizedRedirect(role, 'https://evil.example'), home);
    assert.equal(getAuthorizedRedirect(role, 'javascript:alert(1)'), home);
    assert.equal(getAuthorizedRedirect(role, '/\\evil.example'), home);
  }
});
