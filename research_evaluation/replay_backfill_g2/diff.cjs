// G2: compare two snapshots field by field.
// node research_evaluation/replay_backfill_g2/diff.cjs <before.json> <after.json> <out.json>
'use strict';
const fs = require('node:fs');

const TARGETS = ['5', '6', '7', '14', '23', '39'];
const BACKFILL_FIELDS = ['winning_option', 'tied'];

const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);

function diff(before, after, compared) {
  const key = (p) => p.id;
  const b = new Map(before.proposals.map((p) => [key(p), p]));
  const a = new Map(after.proposals.map((p) => [key(p), p]));
  const changes = [];
  for (const id of new Set([...b.keys(), ...a.keys()])) {
    const x = b.get(id), y = a.get(id);
    if (!x || !y) {
      changes.push({ id, on_chain_id: (x || y).on_chain_id, field: '(row)', before: x ? 'present' : 'absent', after: y ? 'present' : 'absent', compared: true });
      continue;
    }
    for (const f of new Set([...Object.keys(x), ...Object.keys(y)]))
      if (!same(x[f], y[f])) changes.push({ id, on_chain_id: y.on_chain_id, field: f, before: x[f] ?? null, after: y[f] ?? null, compared: compared.includes(f) });
  }
  const isTargetBackfill = (c) => TARGETS.includes(String(c.on_chain_id)) && BACKFILL_FIELDS.includes(c.field);
  const targets = TARGETS.map((oc) => {
    const x = before.proposals.find((p) => String(p.on_chain_id) === oc);
    const y = after.proposals.find((p) => String(p.on_chain_id) === oc);
    return {
      on_chain_id: oc,
      id: y?.id ?? x?.id ?? null,
      before: x ? { winning_option: x.winning_option, tied: x.tied } : null,
      after: y ? { winning_option: y.winning_option, tied: y.tied } : null,
      filled: y ? y.winning_option != null && y.tied != null : false,
    };
  });
  return {
    proposals_before: before.proposals.length,
    proposals_after: after.proposals.length,
    targets,
    all_targets_filled: targets.every((t) => t.filled),
    expected_changes: changes.filter(isTargetBackfill),
    unexpected_compared_changes: changes.filter((c) => c.compared && !isTargetBackfill(c)),
    other_changes: changes.filter((c) => !c.compared),
  };
}

module.exports = { TARGETS, diff };

if (require.main === module) {
  const [bf, af, out] = process.argv.slice(2);
  if (!out) throw new Error('usage: diff.cjs <before.json> <after.json> <out.json>');
  const before = JSON.parse(fs.readFileSync(bf, 'utf8'));
  const after = JSON.parse(fs.readFileSync(af, 'utf8'));
  const r = { before_file: bf, after_file: af, ...diff(before, after, before.compared_fields) };
  fs.writeFileSync(out, JSON.stringify(r, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ all_targets_filled: r.all_targets_filled, expected: r.expected_changes.length, unexpected_compared: r.unexpected_compared_changes.map((c) => `${c.on_chain_id}.${c.field}`), other: r.other_changes.map((c) => `${c.on_chain_id}.${c.field}`) }));
}
