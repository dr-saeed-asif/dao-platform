'use strict';
// T8/H4: the age of every scan anchor a verifier run reused, from its verifier_reports.json and the
// anchor files themselves (created_at). Read-only on both; the verifier is not changed.
//   node anchor_ages.cjs <run folder> <anchor folder>   -> writes <run folder>/anchor_ages.csv (new file)
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const FIELDS = ['proposal_id', 'on_chain_id', 'status', 'anchor_status', 'anchor_reason', 'anchor_block', 'pinned_block',
  'age_blocks', 'anchor_created_utc', 'observed_utc', 'age_s', 'anchor_file', 'anchor_file_sha256_matches', 'anchor_written_block'];

const anchorFile = (dir, r, block) =>
  path.join(dir, `${r.chain_id}_${String(r.contract).toLowerCase()}_${r.on_chain_id}`, `${String(block).padStart(20, '0')}.json`);

function ages(reports, anchorDir) {
  return reports.filter((r) => r.on_chain_id != null).map((r) => {
    const scan = r.event_scan || {};
    const a = scan.anchor || null;
    const row = { proposal_id: r.proposal_id, on_chain_id: r.on_chain_id, status: r.status, anchor_status: a ? a.status : 'none',
      anchor_reason: a && a.reason ? a.reason : '', anchor_block: a && a.block ? a.block : '', pinned_block: r.block_number ?? '',
      age_blocks: '', anchor_created_utc: '', observed_utc: r.observed_at ?? '', age_s: '', anchor_file: '', anchor_file_sha256_matches: '',
      anchor_written_block: scan.anchor_written ? scan.anchor_written.block : '' };
    if (a && a.block) {
      if (r.block_number != null) row.age_blocks = String(BigInt(r.block_number) - BigInt(a.block));
      const file = anchorFile(anchorDir, r, a.block);
      row.anchor_file = path.relative(anchorDir, file).replace(/\\/g, '/');
      if (fs.existsSync(file)) {
        const bytes = fs.readFileSync(file);
        const created = JSON.parse(bytes.toString('utf8')).created_at;
        row.anchor_created_utc = created || '';
        row.anchor_file_sha256_matches = a.file_sha256 ? String(crypto.createHash('sha256').update(bytes).digest('hex') === a.file_sha256) : '';
        if (created && r.observed_at) row.age_s = ((Date.parse(r.observed_at) - Date.parse(created)) / 1000).toFixed(1);
      }
    }
    return row;
  });
}

const csvCell = (v) => (/[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));
const toCsv = (rows) => [FIELDS.join(','), ...rows.map((r) => FIELDS.map((f) => csvCell(r[f] ?? '')).join(','))].join('\n') + '\n';

function writeFor(runDir, anchorDir) {
  const reports = JSON.parse(fs.readFileSync(path.join(runDir, 'verifier_reports.json'), 'utf8'));
  const rows = ages(reports, anchorDir);
  fs.writeFileSync(path.join(runDir, 'anchor_ages.csv'), toCsv(rows), { flag: 'wx' });
  return rows;
}

function digest(rows) {
  const used = rows.filter((r) => r.anchor_status === 'used' && r.age_s !== '').map((r) => Number(r.age_s)).sort((x, y) => x - y);
  const counts = rows.reduce((m, r) => ((m[r.anchor_status] = (m[r.anchor_status] || 0) + 1), m), {});
  return { anchor_status_counts: counts, used_n: used.length, age_s_min: used[0] ?? null, age_s_median: used.length ? used[Math.floor((used.length - 1) / 2)] : null,
    age_s_max: used.length ? used[used.length - 1] : null, rejected: rows.filter((r) => r.anchor_status === 'rejected').map((r) => ({ on_chain_id: r.on_chain_id, reason: r.anchor_reason })) };
}

module.exports = { FIELDS, ages, toCsv, writeFor, digest, anchorFile };

if (require.main === module) {
  const [runDir, anchorDir] = process.argv.slice(2);
  if (!runDir || !anchorDir) throw new Error('usage: anchor_ages.cjs <run folder> <anchor folder>');
  console.log(JSON.stringify(digest(writeFor(path.resolve(runDir), path.resolve(anchorDir)))));
}
