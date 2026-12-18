import { test } from 'node:test';
import assert from 'node:assert/strict';
import { endsSession } from '../src/lib/session.ts';

test('a 401 on an authenticated request ends the session', () => {
  assert.equal(endsSession({ status: 401, url: '/auth/me', sentToken: true }), true);
  assert.equal(endsSession({ status: 401, url: '/reports', sentToken: true }), true);
});

test('a wrong password at sign-in does not end (or pretend to end) a session', () => {
  for (const url of ['/auth/login', '/auth/register', '/auth/google']) {
    assert.equal(endsSession({ status: 401, url, sentToken: true }), false, url);
  }
});

test('anonymous 401s and other statuses are left alone', () => {
  assert.equal(endsSession({ status: 401, url: '/reports', sentToken: false }), false);
  assert.equal(endsSession({ status: 403, url: '/reports', sentToken: true }), false);
  assert.equal(endsSession({ status: 500, url: '/reports', sentToken: true }), false);
  assert.equal(endsSession({ url: '/reports', sentToken: true }), false);
});
