import test from 'node:test';
import assert from 'node:assert/strict';
import {
  backoffDelay,
  countUnread,
  mergeNotification,
  normalizeNotification,
  parseSseChunk,
  queryKeysToRefresh,
  type AppNotification,
} from '../src/lib/liveNotifications.ts';

const note = (id: string, over: Partial<AppNotification> = {}): AppNotification => ({
  id, title: `t${id}`, body: '', notification_type: 'info', is_read: false,
  report_id: null, action_url: null, created_at: '2026-12-22T10:00:00Z', ...over,
});

test('parseSseChunk returns whole events and keeps the partial one', () => {
  const { events, rest } = parseSseChunk('retry: 5000\n: connected\n\ndata: {"a":1}\n\ndata: {"b"');
  assert.deepEqual(events, ['{"a":1}']);
  assert.equal(rest, 'data: {"b"');
  const next = parseSseChunk(rest + ':2}\n\n');
  assert.deepEqual(next.events, ['{"b":2}']);
  assert.equal(next.rest, '');
});

test('parseSseChunk ignores heartbeat comments and handles CRLF', () => {
  const { events } = parseSseChunk(': heartbeat\r\n\r\nid: 7\r\ndata: {"x":true}\r\n\r\n');
  assert.deepEqual(events, ['{"x":true}']);
});

test('normalizeNotification accepts stream and list shapes and rejects junk', () => {
  const live = normalizeNotification({ id: 'a', title: 'New work order', type: 'assignment', action_url: '/team/jobs?job=1' });
  assert.equal(live?.notification_type, 'assignment');
  assert.equal(live?.is_read, false);
  const listed = normalizeNotification({ id: 'b', title: 'x', notification_type: 'status_change', is_read: true, body: 'y' });
  assert.equal(listed?.is_read, true);
  assert.equal(normalizeNotification(null), null);
  assert.equal(normalizeNotification({ title: 'no id' }), null);
  assert.equal(normalizeNotification('text'), null);
});

test('mergeNotification puts new items first and never duplicates', () => {
  const list = [note('1'), note('2')];
  assert.deepEqual(mergeNotification(list, note('3')).map((n) => n.id), ['3', '1', '2']);
  assert.deepEqual(mergeNotification(list, note('2', { title: 'new' })).map((n) => n.id), ['2', '1']);
});

test('a late event does not turn a read notification back into unread', () => {
  const merged = mergeNotification([note('1', { is_read: true })], note('1'));
  assert.equal(merged[0].is_read, true);
});

test('mergeNotification keeps at most 100 items', () => {
  let list: AppNotification[] = [];
  for (let i = 0; i < 130; i++) list = mergeNotification(list, note(String(i)));
  assert.equal(list.length, 100);
  assert.equal(list[0].id, '129');
});

test('countUnread', () => {
  assert.equal(countUnread(undefined), 0);
  assert.equal(countUnread([note('1'), note('2', { is_read: true }), note('3')]), 2);
});

test('backoffDelay grows, is capped and stays within jitter bounds', () => {
  assert.equal(backoffDelay(1, () => 0.5), 2000);
  assert.equal(backoffDelay(2, () => 0.5), 4000);
  assert.equal(backoffDelay(20, () => 0.5), 30000);
  assert.ok(backoffDelay(3, () => 0) >= 6400 && backoffDelay(3, () => 1) <= 9600);
});

test('queryKeysToRefresh maps events to the lists they change', () => {
  assert.deepEqual(queryKeysToRefresh('assignment'), ['team-jobs']);
  assert.ok(queryKeysToRefresh('completion_submitted').includes('reports'));
  assert.deepEqual(queryKeysToRefresh('something_else'), []);
});
