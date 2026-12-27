import json
from pathlib import Path
import tempfile
import unittest
from reports import local_reports


class ExportTests(unittest.TestCase):
    def test_sorts_each_kind_and_filters_offline(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder/'receipts.json').write_text('{}')
            for n, kind in enumerate(['crashDiagnostics', 'hangDiagnostics']):
                value = {'timeStampEnd': f'2025-01-0{n+1}T00:00:00Z', kind: [{'diagnosticMetaData': {'signal': 5}}]}
                (folder/f'report-{n}.json').write_text(json.dumps(value))
            self.assertEqual([r[1] for r in local_reports(folder)], ['report-1.json', 'report-0.json'])
            self.assertEqual([r[1] for r in local_reports(folder, 'HANG')], ['report-1.json'])
