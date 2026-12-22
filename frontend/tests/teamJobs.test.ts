import test from 'node:test';
import assert from 'node:assert/strict';
import {
  directionsUrl, filterJobs, groupOf, isNewSince, isOverdue, sortJobs, summarize, type RepairJob,
} from '../src/lib/teamJobs.ts';

const job = (ref: string, over: Partial<RepairJob> = {}): RepairJob => ({
  assignment_id: `a-${ref}`, report_id: `r-${ref}`, public_ref: ref, status: 'assigned', damage_type: 'pothole',
  severity: 'moderate', latitude: null, longitude: null, address_hint: null, description: null, team_id: 't',
  team_name: 'Team Alpha', target_date: null, assignment_notes: null, completion_notes: null,
  assigned_at: '2026-12-20T10:00:00Z', media_assets: [], ...over,
});

test('groupOf maps statuses to the four dashboard groups', () => {
  assert.equal(groupOf('assigned'), 'todo');
  assert.equal(groupOf('in_progress'), 'active');
  assert.equal(groupOf('pending_verification'), 'review');
  assert.equal(groupOf('resolved'), 'done');
  assert.equal(groupOf('rejected'), 'done');
});

test('the newest assignment from the coordinator comes first', () => {
  const list = [
    job('OLD', { assigned_at: '2026-12-01T00:00:00Z' }),
    job('NEW', { assigned_at: '2026-12-22T09:00:00Z' }),
    job('MID', { assigned_at: '2026-12-10T00:00:00Z' }),
  ];
  assert.deepEqual(sortJobs(list, 'newest').map((j) => j.public_ref), ['NEW', 'MID', 'OLD']);
  assert.deepEqual(list.map((j) => j.public_ref), ['OLD', 'NEW', 'MID'], 'input is not mutated');
});

test('priority sort puts the highest score first and unscored jobs last', () => {
  const list = [job('A', { priority_score: 3 }), job('B', { priority_score: null }), job('C', { priority_score: 9 })];
  assert.deepEqual(sortJobs(list, 'priority').map((j) => j.public_ref), ['C', 'A', 'B']);
});

test('target-date sort puts the nearest date first and undated jobs last', () => {
  const list = [
    job('A', { target_date: '2026-12-30T00:00:00Z' }), job('B'), job('C', { target_date: '2026-12-24T00:00:00Z' }),
  ];
  assert.deepEqual(sortJobs(list, 'due').map((j) => j.public_ref), ['C', 'A', 'B']);
});

test('severity sort ranks critical above low and falls back to newest', () => {
  const list = [
    job('L', { severity: 'low' }), job('C1', { severity: 'critical', assigned_at: '2026-12-01T00:00:00Z' }),
    job('C2', { severity: 'critical', assigned_at: '2026-12-02T00:00:00Z' }), job('X', { severity: null }),
  ];
  assert.deepEqual(sortJobs(list, 'severity').map((j) => j.public_ref), ['C2', 'C1', 'L', 'X']);
});

test('filterJobs separates open work from review and completed, and searches text', () => {
  const list = [
    job('A', { status: 'assigned', address_hint: 'Ring Road' }),
    job('B', { status: 'in_progress' }),
    job('C', { status: 'pending_verification' }),
    job('D', { status: 'resolved' }),
  ];
  assert.deepEqual(filterJobs(list, 'open', '').map((j) => j.public_ref), ['A', 'B']);
  assert.deepEqual(filterJobs(list, 'review', '').map((j) => j.public_ref), ['C']);
  assert.deepEqual(filterJobs(list, 'done', '').map((j) => j.public_ref), ['D']);
  assert.equal(filterJobs(list, 'all', '').length, 4);
  assert.deepEqual(filterJobs(list, 'all', 'ring').map((j) => j.public_ref), ['A']);
  assert.deepEqual(filterJobs(list, 'all', ' pav ').length, 0);
});

test('summarize counts each group and overdue open jobs only', () => {
  const now = new Date('2026-12-22T12:00:00Z').getTime();
  const list = [
    job('A', { target_date: '2026-12-20T00:00:00Z' }),                       // overdue, to start
    job('B', { status: 'in_progress', target_date: '2026-12-30T00:00:00Z' }),  // not yet due
    job('C', { status: 'resolved', target_date: '2026-12-01T00:00:00Z' }),     // finished: never overdue
  ];
  assert.deepEqual(summarize(list, now), { todo: 1, active: 1, review: 0, done: 1, overdue: 1, total: 3 });
  assert.equal(isOverdue(list[2], now), false);
});

test('isNewSince flags jobs assigned after the last visit only', () => {
  const j = job('A', { assigned_at: '2026-12-22T10:00:00Z' });
  assert.equal(isNewSince(j, '2026-12-22T09:00:00Z'), true);
  assert.equal(isNewSince(j, '2026-12-22T11:00:00Z'), false);
  assert.equal(isNewSince(j, null), false);
});

test('directionsUrl needs coordinates', () => {
  assert.equal(directionsUrl(job('A')), null);
  assert.match(directionsUrl(job('A', { latitude: 23.2, longitude: 72.6 }))!, /destination=23\.2,72\.6$/);
});
