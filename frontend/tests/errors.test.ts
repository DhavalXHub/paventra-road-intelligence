import { test } from 'node:test';
import assert from 'node:assert/strict';
import { apiErrorMessage } from '../src/lib/errors.ts';

const err = (detail: unknown) => ({ response: { data: { detail } } });

test('string details are returned unchanged', () => {
  assert.equal(apiErrorMessage(err('Invalid coordinates'), 'x'), 'Invalid coordinates');
});

test('FastAPI 422 arrays become one readable string instead of objects', () => {
  const msg = apiErrorMessage(
    err([
      { type: 'string_too_short', loc: ['body', 'password'], msg: 'String should have at least 8 characters' },
      { type: 'missing', loc: ['body', 'image'], msg: 'Field required' },
    ]),
    'fallback',
  );
  assert.equal(typeof msg, 'string');
  assert.equal(msg, 'password: String should have at least 8 characters; image: Field required');
});

test('anything unusable falls back', () => {
  for (const e of [undefined, null, {}, new Error('boom'), err(undefined), err(''), err({ a: 1 }), err([]), err([{}])]) {
    assert.equal(apiErrorMessage(e, 'fallback'), 'fallback');
  }
});
