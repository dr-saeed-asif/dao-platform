// node --test research_evaluation/replay_backfill_g2/test_g2.cjs
'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { diff, TARGETS } = require('./diff.cjs');
const { COMPARED } = require('./snapshot.cjs');

const row = (oc, extra = {}) => ({ id: `p${oc}`, on_chain_id: oc, status: 'FINALIZED', winning_option: null, tied: null, total_votes: '0', updated_at: 't0', ...extra });
const snap = (rows) => ({ compared_fields: COMPARED, proposals: rows });

test('backfill of the six targets is expected; nothing else', () => {
  const before = snap([...TARGETS.map((t) => row(t)), row('1', { status: 'ACTIVE', winning_option: null })]);
  const after = snap([...TARGETS.map((t) => row(t, { winning_option: 0, tied: true })), row('1', { status: 'ACTIVE' })]);
  const r = diff(before, after, COMPARED);
  assert.strictEqual(r.all_targets_filled, true);
  assert.strictEqual(r.expected_changes.length, 12);
  assert.deepStrictEqual(r.unexpected_compared_changes, []);
  assert.deepStrictEqual(r.other_changes, []);
});

test('a compared-field change on another proposal is reported as unexpected', () => {
  const before = snap([row('1', { status: 'ACTIVE' }), row('5')]);
  const after = snap([row('1', { status: 'CLOSED' }), row('5', { winning_option: 1, tied: false })]);
  const r = diff(before, after, COMPARED);
  assert.deepStrictEqual(r.unexpected_compared_changes.map((c) => `${c.on_chain_id}.${c.field}`), ['1.status']);
  assert.strictEqual(r.all_targets_filled, false); // 6,7,14,23,39 missing from the fixture
});

test('a target change outside winner/tie is unexpected; non-compared changes are listed separately', () => {
  const before = snap([row('5', { finalized_at: 'a' })]);
  const after = snap([row('5', { winning_option: 1, tied: false, finalized_at: 'b', updated_at: 't1' })]);
  const r = diff(before, after, COMPARED);
  assert.deepStrictEqual(r.unexpected_compared_changes.map((c) => c.field), ['finalized_at']);
  assert.deepStrictEqual(r.other_changes.map((c) => c.field), ['updated_at']);
});

test('added or removed proposals are unexpected', () => {
  const r = diff(snap([row('1')]), snap([row('1'), row('99')]), COMPARED);
  assert.deepStrictEqual(r.unexpected_compared_changes.map((c) => `${c.on_chain_id}.${c.field}`), ['99.(row)']);
});

test('target fields are the verifier comparisons for winner and tie', () => {
  for (const f of ['winning_option', 'tied', 'status', 'finalized_at', 'active_assignments', 'votes_count']) assert.ok(COMPARED.includes(f), f);
});

const { guard } = require('./replay.cjs');
test('replay refuses anything but the dev API', () => {
  assert.throws(() => guard({ NODE_ENV: 'production', DEV_AUTH_BYPASS_ENABLED: 'true', DAO_ADMIN_ADDRESS: '0x1' }), /production/);
  assert.throws(() => guard({ NODE_ENV: 'development', DEV_AUTH_BYPASS_ENABLED: 'false', DAO_ADMIN_ADDRESS: '0x1' }), /not the dev API/);
  assert.throws(() => guard({ NODE_ENV: 'development', DEV_AUTH_BYPASS_ENABLED: 'true' }), /DAO_ADMIN_ADDRESS/);
  assert.deepStrictEqual(guard({ NODE_ENV: 'development', DEV_AUTH_BYPASS_ENABLED: 'true', DAO_ADMIN_ADDRESS: '0x1', PORT: '3000' }), { port: 3000, admin: '0x1' });
});
