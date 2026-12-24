# -*- coding: utf-8 -*-
"""Tests UpdateRaw with binary data through examples/accelerator.py.

Needs the same setup as test_rescle.py.
"""
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path[:0] = [ROOT, os.path.join(ROOT, 'examples')]
import accelerator  # noqa: E402
import rescle  # noqa: E402

CTRL_S = [accelerator.FVIRTKEY | accelerator.FCONTROL, ord('S'), 40001]
F5 = [accelerator.FVIRTKEY, 0x74, 40002]
CHAR = [0, ord('a'), 40003]  # a character instead of a virtual key
TABLE = [CTRL_S, F5, CHAR]
LANG = 1042


class AcceleratorExampleTest(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.exe = os.path.join(self.tmpdir, u'sample.exe')
        shutil.copy(os.environ['RESCLE_SAMPLE_EXE'], self.exe)
        self.assertTrue(accelerator.write_table(self.exe, 1, LANG, TABLE))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def check_unchanged(self):
        self.assertEqual(accelerator.read_table(self.exe, 1), (LANG, TABLE))

    def test_change_shortcut(self):
        self.check_unchanged()
        self.assertEqual(accelerator.main([self.exe, '1', '40001', 'Ctrl+Shift+F12']), 0)
        flags = accelerator.FVIRTKEY | accelerator.FCONTROL | accelerator.FSHIFT
        self.assertEqual(accelerator.read_table(self.exe, 1), (LANG, [[flags, 0x7B, 40001], F5, CHAR]))

    def test_written_bytes(self):
        with open(self.exe, 'rb') as f:
            self.assertIn(b'\x09\x00\x53\x00\x41\x9c\x00\x00'
                          b'\x01\x00\x74\x00\x42\x9c\x00\x00'
                          b'\x80\x00\x61\x00\x43\x9c\x00\x00', f.read())

    def test_shortcut_in_use(self):
        self.assertEqual(accelerator.main([self.exe, '1', '40002', 'Ctrl+S']), 1)
        self.check_unchanged()

    def test_table_must_exist_in_one_language(self):
        self.assertEqual(accelerator.main([self.exe, '2']), 1)
        self.assertTrue(accelerator.write_table(self.exe, 1, 1033, TABLE))
        self.assertEqual(accelerator.main([self.exe, '1', '40001', 'Ctrl+A']), 1)

    def test_unknown_command_or_key_changes_nothing(self):
        self.assertEqual(accelerator.main([self.exe, '1', '5', 'Ctrl+A']), 1)
        self.assertEqual(accelerator.main([self.exe, '1', '40001', 'Ctrl+Nope']), 1)
        self.check_unchanged()

    def update_raw(self, data, size, type=u'#9'):
        return rescle.ResourceUpdater.UpdateRaw(self.exe, LANG, type, 1, data, size, False)

    def test_update_raw_checks_data(self):
        self.assertRaises(ValueError, self.update_raw, b'12345678', 9)
        self.assertRaises(TypeError, self.update_raw, 123, 8)
        for type in (u'#', u'#0', u'#9x', u'# 9', u'#-1', u'#65545', u'#99999999999', u'#PNG'):
            self.assertRaises(ValueError, self.update_raw, b'12345678', 8, type)
        self.check_unchanged()

    def test_update_raw_none_deletes(self):
        self.assertTrue(self.update_raw(None, 0))
        self.assertRaises(ValueError, accelerator.read_table, self.exe, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
