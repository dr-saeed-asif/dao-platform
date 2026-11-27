"""T8: freeze the corpus v2 documents (SHA-256 list).

Hashes every PDF and its human-written sidecar in the input folder, together with the pipeline ledger
(evidence ID, manifest hash, draft and on-chain IDs). Refuses to run if any document has not completed
every pipeline step through `link`, and never overwrites an existing freeze.

    python freeze_corpus.py [--incoming DIR] [--out DIR]     # writes FREEZE_corpus.json
"""
import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUIRED_STEPS = ('stage', 'manifest', 'draft', 'publish', 'link')


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(incoming: Path, out: Path):
    target = out / 'FREEZE_corpus.json'
    if target.exists():
        raise SystemExit(f'{target} already exists; a freeze is never overwritten')
    pdfs = sorted(incoming.glob('*.pdf'))
    if not pdfs:
        raise SystemExit('no PDFs to freeze')
    entries, problems = [], []
    for pdf in pdfs:
        side, ledger_file = pdf.with_suffix('.proposal.json'), out / 'ledger' / f'{pdf.stem}.json'
        if not side.exists() or not ledger_file.exists():
            problems.append(f'{pdf.name}: missing sidecar or ledger')
            continue
        ledger = json.loads(ledger_file.read_text(encoding='utf-8'))
        missing = [s for s in REQUIRED_STEPS if s not in ledger.get('steps', {})]
        if missing:
            problems.append(f'{pdf.name}: pipeline steps not completed {missing}')
            continue
        if ledger.get('pdf_sha256') != sha256_file(pdf) or ledger.get('sidecar_sha256') != sha256_file(side):
            problems.append(f'{pdf.name}: file changed after it was ingested')
            continue
        s = ledger['steps']
        entries.append({'name': pdf.stem, 'pdf': pdf.name, 'pdf_sha256': sha256_file(pdf), 'sidecar_sha256': sha256_file(side),
                        'ledger_sha256': sha256_file(ledger_file), 'evidence_id': s['stage']['evidence_id'],
                        'metadata_hash': s['manifest']['metadataHash'], 'proposal_id': s['draft']['proposal_id'],
                        'on_chain_proposal_id': s['publish'].get('onChainProposalId'), 'transaction_hash': s['publish'].get('transactionHash')})
    if problems:
        raise SystemExit('refusing to freeze:\n  ' + '\n  '.join(problems))
    body = {'frozen_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'documents': entries,
            'list_sha256': hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()}
    target.write_text(json.dumps(body, indent=2) + '\n', encoding='utf-8')
    return body


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument('--incoming', default=str(HERE / 'incoming'))
    p.add_argument('--out', default=str(HERE))
    a = p.parse_args(argv)
    body = freeze(Path(a.incoming), Path(a.out))
    print(json.dumps({'documents': len(body['documents']), 'list_sha256': body['list_sha256']}))


if __name__ == '__main__':
    sys.exit(main())
