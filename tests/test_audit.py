import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from bg_vat_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Bulgarian VAT', 'Bulgaria VAT', 'Bulgarian VAT number', 'BG VAT'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```python\nvalidate BG VAT\n```\n~~~\ncheck Bulgarian VAT\n~~~')), (False, False))
        self.assertEqual(claims('We validate VAT'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.bg.vat\nstdnum.bg.vat.validate(x)', 'import stdnum.bg.vat as v\nv.is_valid(x)', 'from stdnum.bg import vat as v\nv.validate(x)', 'from stdnum.bg.vat import validate as v\nv(x)', 'validate_bg_vat(x)', 'is_valid_bg_vat(x)', 'check_bg_vat(x)', 'verify_bg_vat(x)', 'validate_bulgarian_vat(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.bg.vat import validate\nvalidate = other\nvalidate(x)', 'from stdnum.bg import vat as v\nv = other\nv.validate(x)', 'import stdnum.bg.egn\nstdnum.bg.egn.validate(x)', 'import stdnum.bg.pnf as v\nv.validate(x)', 'import stdnum.eu.vat as v\nv.validate(x)', 'from stdnum.bg.egn import validate as validate_bg_vat\nvalidate_bg_vat(x)', 'import stdnum.bg.pnf as v\nv.check_bg_vat(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Bulgarian VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.bg.vat import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'bg_vat_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-bg-vat-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Bulgarian VAT.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.bg.vat import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-bg-vat-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'bg_vat_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'bg_vat_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.bg import vat as m
        for name in ('validate', 'is_valid', 'compact', 'calc_check_digit_legal', 'calc_check_digit_other'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'checksum', 'info', 'split', 'mask', 'calc_check_digit'):
            self.assertFalse(hasattr(m, name))

    def test_valid_and_compact(self):
        from stdnum.bg import vat as m
        for value in ('BG 175 074 752', '175074752', '175-074-752', '175.074.752', ' bg175074752 ', '１７５０７４７５２'):
            self.assertEqual(m.validate(value), '175074752')
            self.assertTrue(m.is_valid(value))
        for value in ('000000000', '7111042925', '0000000000', '1111111111'):
            self.assertEqual(m.validate(value), value)
            self.assertTrue(m.is_valid(value))
        for value, expected in (('abcdefghij', 'ABCDEFGHIJ'), ('BG', ''), ('', ''), ('175/074/752', '175/074/752')):
            self.assertEqual(m.compact(value), expected)
        for value, expected in (('17507475', '2'), ('00000000', '0'), ('11111111', '3')):
            self.assertEqual(m.calc_check_digit_legal(value), expected)
        for value, expected in (('711104292', '0'), ('000000000', '0'), ('123456789', '2')):
            self.assertEqual(m.calc_check_digit_other(value), expected)

    def test_errors(self):
        from stdnum.bg import vat as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidChecksum, ('175074751', '111111111', '123456789', '1750747520')), (InvalidFormat, ('17507475A', '', 'abcdefghij', 'BG', '175/074/752')), (InvalidLength, ('123',))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
