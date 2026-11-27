"""T8: corpus v2 ingestion through the platform's normal upload and manifest-hash anchoring flow.

For every `<name>.pdf` in an input folder (default `incoming/`) with a human-written sidecar
`<name>.proposal.json`, the pipeline drives the existing API, exactly as the web app does:

  1. POST /v1/artefacts/stage                  multipart upload; returns evidence IDs and content hashes
  2. POST /v1/artefacts/manifest               canonical proposal manifest; returns metadataURI + metadataHash
  3. POST /v1/proposals                        draft proposal (the server re-validates the manifest hash)
  4. POST /v1/proposals/{id}/publish           on-chain createProposal; anchors metadataHash on CyberChain
  5. POST /v1/proposals/{id}/artefacts/link    links the artefacts once the indexer has seen ProposalCreated

This tool writes no governance content: titles, descriptions, options and voting windows come only
from the sidecar a human wrote. It never edits a PDF.

    python pipeline.py validate [--incoming DIR]                       # local checks only, no network
    python pipeline.py prepare  --api URL --actor 0x.. [--incoming DIR] # steps 1-3 (no chain transaction)
    python pipeline.py publish  --api URL --actor 0x.. --i-understand-this-sends-chain-transactions
    python pipeline.py link     --api URL --actor 0x..                 # step 5, after the indexer caught up

Every step appends to `ledger/<name>.json`, so a run can resume and the freeze script can hash it.
"""
import argparse
import hashlib
import json
import re
import sys
import uuid
from pathlib import Path
from urllib import error, request

HERE = Path(__file__).resolve().parent
SIDE_KEYS = {'daoId', 'title', 'purpose', 'description', 'proposalType', 'options', 'startsAt', 'endsAt'}
PROPOSAL_TYPES = {'STANDARD', 'TREASURY', 'PARAMETER_CHANGE', 'MEMBERSHIP', 'OTHER'}   # domain ProposalType
MIN_PAGES = 2


class PipelineError(Exception):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pdf_pages(data: bytes) -> int:
    """Page count from the PDF object structure (no third-party parser). 0 if not a PDF."""
    if not data.startswith(b'%PDF-'):
        return 0
    return len(re.findall(rb'/Type\s*/Page(?![a-zA-Z])', data))


def discover(incoming: Path):
    items = []
    for pdf in sorted(incoming.glob('*.pdf')):
        side = pdf.with_suffix('.proposal.json')
        items.append((pdf.stem, pdf, side))
    return items


def validate_item(name, pdf: Path, side: Path, allowed_types=PROPOSAL_TYPES):
    """Return (sidecar dict, problems). Problems are reported, never fixed automatically."""
    problems = []
    data = pdf.read_bytes()
    pages = pdf_pages(data)
    if pages == 0:
        problems.append('not a PDF')
    elif pages < MIN_PAGES:
        problems.append(f'only {pages} page(s); corpus v2 requires multi-page PDFs')
    if not side.exists():
        return None, problems + [f'missing sidecar {side.name} (must be written by a human)']
    try:
        meta = json.loads(side.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        return None, problems + [f'sidecar is not valid JSON: {exc}']
    missing = SIDE_KEYS - set(meta)
    if missing:
        problems.append(f'sidecar missing {sorted(missing)}')
    if meta.get('proposalType') not in allowed_types:
        problems.append(f"proposalType must be one of {sorted(allowed_types)}")
    options = meta.get('options')
    if not isinstance(options, list) or not 2 <= len(options) <= 10 or not all(isinstance(o, str) and o.strip() for o in options):
        problems.append('options must be 2-10 non-empty strings')
    if str(meta.get('endsAt', '')) <= str(meta.get('startsAt', '')):
        problems.append('endsAt must follow startsAt')
    return meta, problems


class Api:
    def __init__(self, base, actor, opener=request.urlopen):
        self.base, self.actor, self.opener = base.rstrip('/'), actor, opener

    def call(self, method, path, body=None, headers=None, raw=None, content_type='application/json'):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        req = request.Request(self.base + path, data=data, method=method,
                              headers={'content-type': content_type, 'x-wallet-address': self.actor, **(headers or {})})
        try:
            with self.opener(req, timeout=120) as response:
                return json.loads(response.read() or b'null')
        except error.HTTPError as exc:
            raise PipelineError(f'{method} {path} -> HTTP {exc.code}: {exc.read()[:300].decode("utf8", "replace")}') from None

    def stage(self, pdf: Path):
        boundary = 'corpusv2' + uuid.uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{pdf.name}"\r\n'
                f'Content-Type: application/pdf\r\n\r\n').encode() + pdf.read_bytes() + f'\r\n--{boundary}--\r\n'.encode()
        return self.call('POST', '/v1/artefacts/stage', raw=body, content_type=f'multipart/form-data; boundary={boundary}')


def ledger_path(out: Path, name):
    return out / 'ledger' / f'{name}.json'


def load_ledger(out, name):
    p = ledger_path(out, name)
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'name': name, 'steps': {}}


def save_ledger(out, name, ledger):
    p = ledger_path(out, name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(ledger, indent=2) + '\n', encoding='utf-8')


def prepare(api: Api, incoming: Path, out: Path):
    done = []
    for name, pdf, side in discover(incoming):
        meta, problems = validate_item(name, pdf, side)
        if problems:
            raise PipelineError(f'{name}: ' + '; '.join(problems))
        ledger = load_ledger(out, name)
        ledger['pdf_sha256'], ledger['sidecar_sha256'] = sha256(pdf.read_bytes()), sha256(side.read_bytes())
        steps = ledger['steps']
        if 'stage' not in steps:
            staged = api.stage(pdf)['items']
            if len(staged) != 1 or staged[0].get('computed_hash', ledger['pdf_sha256']) != ledger['pdf_sha256']:
                raise PipelineError(f'{name}: staged artefact hash does not match the local PDF')
            steps['stage'] = {'evidence_id': staged[0]['evidence_id'], 'computed_hash': staged[0].get('computed_hash')}
            save_ledger(out, name, ledger)
        if 'manifest' not in steps:
            m = api.call('POST', '/v1/artefacts/manifest', {**{k: meta[k] for k in SIDE_KEYS}, 'evidenceIds': [steps['stage']['evidence_id']]})
            if m['metadataHash'] != sha256(m['canonicalJson'].encode()):
                raise PipelineError(f'{name}: manifest hash does not match its canonical JSON')
            steps['manifest'] = {'metadataHash': m['metadataHash'], 'metadataURI_sha256': sha256(m['metadataURI'].encode())}
            ledger['_metadataURI'] = m['metadataURI']
            save_ledger(out, name, ledger)
        if 'draft' not in steps:
            key = f'corpus-v2-{name}-{ledger["pdf_sha256"][:16]}'
            draft = api.call('POST', '/v1/proposals', {
                'daoId': meta['daoId'], 'title': meta['title'], 'purpose': meta['purpose'], 'description': meta['description'],
                'type': meta['proposalType'], 'optionLabels': meta['options'], 'startsAt': meta['startsAt'], 'endsAt': meta['endsAt'],
                'metadataURI': ledger['_metadataURI'], 'metadataHash': steps['manifest']['metadataHash']}, headers={'idempotency-key': key})
            steps['draft'] = {'proposal_id': (draft.get('proposal') or draft)['id'], 'idempotency_key': key}   # {proposal: view, transaction}
            save_ledger(out, name, ledger)
        done.append(name)
    return done


def publish(api: Api, out: Path):
    published = []
    for p in sorted((out / 'ledger').glob('*.json')):
        ledger = json.loads(p.read_text(encoding='utf-8'))
        steps = ledger['steps']
        if 'draft' in steps and 'publish' not in steps:
            r = api.call('POST', f"/v1/proposals/{steps['draft']['proposal_id']}/publish")
            steps['publish'] = {k: r.get(k) for k in ('onChainProposalId', 'transactionHash', 'blockNumber', 'blockHash', 'status')}
            save_ledger(out, ledger['name'], ledger)
            published.append(ledger['name'])
    return published


def link(api: Api, out: Path):
    linked = []
    for p in sorted((out / 'ledger').glob('*.json')):
        ledger = json.loads(p.read_text(encoding='utf-8'))
        steps = ledger['steps']
        if 'publish' in steps and 'link' not in steps:
            on_chain = steps['publish'].get('onChainProposalId')
            r = api.call('POST', f"/v1/proposals/{steps['draft']['proposal_id']}/artefacts/link",
                         {'evidenceIds': [steps['stage']['evidence_id']], **({'onChainProposalId': str(on_chain)} if on_chain is not None else {})})
            steps['link'] = {'linked': True, 'response_sha256': sha256(json.dumps(r, sort_keys=True).encode())}
            save_ledger(out, ledger['name'], ledger)
            linked.append(ledger['name'])
    return linked


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', choices=['validate', 'prepare', 'publish', 'link'])
    p.add_argument('--incoming', default=str(HERE / 'incoming'))
    p.add_argument('--out', default=str(HERE))
    p.add_argument('--api')
    p.add_argument('--actor')
    p.add_argument('--i-understand-this-sends-chain-transactions', action='store_true', dest='confirm')
    a = p.parse_args(argv)
    incoming, out = Path(a.incoming), Path(a.out)
    if a.command == 'validate':
        items = discover(incoming)
        report = {name: validate_item(name, pdf, side)[1] for name, pdf, side in items}
        print(json.dumps({'pdfs': len(items), 'problems': report}, indent=2))
        return 0 if items and not any(report.values()) else 1
    if not a.api or not a.actor:
        p.error('--api and --actor are required for prepare/publish/link')
    api = Api(a.api, a.actor)
    if a.command == 'prepare':
        print(json.dumps({'prepared': prepare(api, incoming, out)}))
    elif a.command == 'publish':
        if not a.confirm:
            p.error('publish sends real CyberChain transactions; add --i-understand-this-sends-chain-transactions')
        print(json.dumps({'published': publish(api, out)}))
    else:
        print(json.dumps({'linked': link(api, out)}))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except PipelineError as exc:
        print(f'PIPELINE ERROR: {exc}', file=sys.stderr)
        sys.exit(2)
