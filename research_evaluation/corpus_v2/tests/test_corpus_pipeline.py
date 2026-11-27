"""T8 tests: corpus v2 pipeline and freeze, on a synthetic test fixture in a temporary folder.

The fixture PDFs contain only the placeholder text "fixture page N"; the sidecar contains placeholder
strings. Nothing is written to research_evaluation/corpus_v2/incoming. A local fake API records the
calls in place of the platform (no database, no chain).

    python -m unittest research_evaluation/corpus_v2/tests/test_corpus_pipeline.py -v
"""
import hashlib
import json
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import freeze_corpus  # noqa: E402
import pipeline  # noqa: E402


def fixture_pdf(pages: int) -> bytes:
    """Minimal valid PDF with `pages` pages of placeholder text."""
    objs = ['<< /Type /Catalog /Pages 2 0 R >>',
            '<< /Type /Pages /Kids [' + ' '.join(f'{3 + 2 * i} 0 R' for i in range(pages)) + f'] /Count {pages} >>']
    for i in range(pages):
        stream = f'BT /F1 12 Tf 72 720 Td (fixture page {i + 1}) Tj ET'
        objs.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R >>')
        objs.append(f'<< /Length {len(stream)} >>\nstream\n{stream}\nendstream')
    out, offsets = b'%PDF-1.4\n', []
    for n, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f'{n} 0 obj\n{body}\nendobj\n'.encode()
    xref = len(out)
    out += f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode() + b''.join(f'{o:010d} 00000 n \n'.encode() for o in offsets)
    return out + f'trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()


SIDECAR = {'daoId': 'fixture-dao', 'title': 'Fixture title', 'purpose': 'Fixture purpose', 'description': 'Fixture description text',
           'proposalType': 'STANDARD', 'options': ['Option A', 'Option B'], 'startsAt': '2030-01-01T00:00:00Z', 'endsAt': '2030-01-08T00:00:00Z'}


class FakeApi(BaseHTTPRequestHandler):
    calls = []
    tamper_stage_hash = False

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers['content-length'] or 0))
        FakeApi.calls.append((self.path, self.headers.get('x-wallet-address'), self.headers.get('idempotency-key')))
        if self.path == '/v1/artefacts/stage':
            pdf = body[body.index(b'%PDF'):body.rindex(b'\r\n--')]
            digest = hashlib.sha256(pdf).hexdigest()
            out = {'items': [{'evidence_id': f'artefact:sha256:{digest}', 'computed_hash': '0' * 64 if FakeApi.tamper_stage_hash else digest}]}
        elif self.path == '/v1/artefacts/manifest':
            canonical = json.dumps(json.loads(body), sort_keys=True, separators=(',', ':'))
            out = {'canonicalJson': canonical, 'metadataURI': 'data:application/json;base64,eA==', 'metadataHash': hashlib.sha256(canonical.encode()).hexdigest()}
        elif self.path == '/v1/proposals':
            out = {'proposal': {'id': 'draft-' + json.loads(body)['metadataHash'][:8]}, 'transaction': None}
        elif self.path.endswith('/publish'):
            out = {'onChainProposalId': '41', 'transactionHash': '0x' + 'ab' * 32, 'blockNumber': '123', 'blockHash': '0x' + 'cd' * 32, 'status': 'CONFIRMED'}
        elif self.path.endswith('/artefacts/link'):
            out = {'linked': json.loads(body)['evidenceIds']}
        else:
            self.send_response(404)
            self.end_headers()
            return
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(('127.0.0.1', 0), FakeApi)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.incoming = self.tmp / 'incoming'
        self.incoming.mkdir()
        FakeApi.calls, FakeApi.tamper_stage_hash = [], False

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def add(self, name, pages=3, sidecar=SIDECAR):
        (self.incoming / f'{name}.pdf').write_bytes(fixture_pdf(pages))
        if sidecar is not None:
            (self.incoming / f'{name}.proposal.json').write_text(json.dumps(sidecar))

    def run_cli(self, *args):
        return pipeline.main([*args, '--incoming', str(self.incoming), '--out', str(self.tmp)])

    def test_page_count_of_fixture(self):
        self.assertEqual(pipeline.pdf_pages(fixture_pdf(3)), 3)
        self.assertEqual(pipeline.pdf_pages(b'not a pdf'), 0)

    def test_validate_reports_single_page_missing_sidecar_and_bad_fields(self):
        self.add('one-page', pages=1)
        self.add('no-sidecar', sidecar=None)
        self.add('bad', sidecar={**SIDECAR, 'proposalType': 'BUDGET', 'options': ['only one'], 'endsAt': '2029-01-01T00:00:00Z'})
        problems = {n: pipeline.validate_item(n, pdf, side)[1] for n, pdf, side in pipeline.discover(self.incoming)}
        self.assertTrue(any('page' in p for p in problems['one-page']))
        self.assertTrue(any('sidecar' in p for p in problems['no-sidecar']))
        self.assertEqual(len(problems['bad']), 3)
        self.assertEqual(self.run_cli('validate'), 1)

    def test_full_flow_prepare_publish_link_and_freeze(self):
        self.add('doc-a')
        self.add('doc-b', pages=5)
        self.assertEqual(self.run_cli('validate'), 0)
        self.run_cli('prepare', '--api', self.url, '--actor', '0xactor')
        self.assertEqual([c[0] for c in FakeApi.calls].count('/v1/proposals'), 2)
        self.assertTrue(all(c[1] == '0xactor' for c in FakeApi.calls))
        self.assertTrue(all(c[2].startswith('corpus-v2-') for c in FakeApi.calls if c[0] == '/v1/proposals'))
        with self.assertRaises(SystemExit):                       # publish needs the explicit flag
            self.run_cli('publish', '--api', self.url, '--actor', '0xactor')
        self.run_cli('publish', '--api', self.url, '--actor', '0xactor', '--i-understand-this-sends-chain-transactions')
        self.run_cli('link', '--api', self.url, '--actor', '0xactor')
        ledger = json.loads((self.tmp / 'ledger' / 'doc-a.json').read_text())
        self.assertEqual(list(ledger['steps']), ['stage', 'manifest', 'draft', 'publish', 'link'])
        self.assertEqual(ledger['steps']['publish']['onChainProposalId'], '41')
        body = freeze_corpus.freeze(self.incoming, self.tmp)
        self.assertEqual([d['name'] for d in body['documents']], ['doc-a', 'doc-b'])
        self.assertEqual(body['documents'][0]['pdf_sha256'], hashlib.sha256((self.incoming / 'doc-a.pdf').read_bytes()).hexdigest())
        with self.assertRaises(SystemExit):                       # never overwritten
            freeze_corpus.freeze(self.incoming, self.tmp)

    def test_prepare_resumes_without_repeating_calls(self):
        self.add('doc-a')
        self.run_cli('prepare', '--api', self.url, '--actor', '0xactor')
        first = len(FakeApi.calls)
        self.run_cli('prepare', '--api', self.url, '--actor', '0xactor')
        self.assertEqual(len(FakeApi.calls), first)

    def test_stage_hash_mismatch_stops_the_pipeline(self):
        self.add('doc-a')
        FakeApi.tamper_stage_hash = True
        with self.assertRaises(pipeline.PipelineError):
            self.run_cli('prepare', '--api', self.url, '--actor', '0xactor')
        self.assertNotIn('/v1/artefacts/manifest', [c[0] for c in FakeApi.calls])

    def test_freeze_refuses_incomplete_or_changed_documents(self):
        self.add('doc-a')
        self.run_cli('prepare', '--api', self.url, '--actor', '0xactor')
        with self.assertRaises(SystemExit) as ctx:
            freeze_corpus.freeze(self.incoming, self.tmp)
        self.assertIn('not completed', str(ctx.exception))
        self.run_cli('publish', '--api', self.url, '--actor', '0xactor', '--i-understand-this-sends-chain-transactions')
        self.run_cli('link', '--api', self.url, '--actor', '0xactor')
        (self.incoming / 'doc-a.pdf').write_bytes(fixture_pdf(4))   # file changed after ingestion
        with self.assertRaises(SystemExit) as ctx:
            freeze_corpus.freeze(self.incoming, self.tmp)
        self.assertIn('changed', str(ctx.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
