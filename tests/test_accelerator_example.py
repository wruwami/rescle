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


class AcceleratorExampleTest(unittest.TestCase):

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.exe = os.path.join(self.tmpdir, u'sample.exe')
        shutil.copy(os.environ['RESCLE_SAMPLE_EXE'], self.exe)
        self.assertTrue(accelerator.write_table(self.exe, 1, [CTRL_S, F5]))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_change_shortcut(self):
        self.assertEqual(accelerator.read_table(self.exe, 1), [CTRL_S, F5])
        self.assertEqual(accelerator.main([self.exe, '1', '40001', 'Ctrl+Shift+F12']), 0)
        flags = accelerator.FVIRTKEY | accelerator.FCONTROL | accelerator.FSHIFT
        self.assertEqual(accelerator.read_table(self.exe, 1), [[flags, 0x7B, 40001], F5])

    def test_unknown_command_or_key_changes_nothing(self):
        self.assertEqual(accelerator.main([self.exe, '1', '5', 'Ctrl+A']), 1)
        self.assertEqual(accelerator.main([self.exe, '1', '40001', 'Ctrl+Nope']), 1)
        self.assertEqual(accelerator.read_table(self.exe, 1), [CTRL_S, F5])

    def update_raw(self, data, size):
        return rescle.ResourceUpdater.UpdateRaw(self.exe, 1033, u'#9', 1, data, size, False)

    def test_update_raw_checks_data(self):
        self.assertRaises(ValueError, self.update_raw, b'12345678', 9)
        self.assertRaises(TypeError, self.update_raw, 123, 8)
        self.assertEqual(accelerator.read_table(self.exe, 1), [CTRL_S, F5])

    def test_update_raw_none_deletes(self):
        self.assertTrue(self.update_raw(None, 0))
        self.assertRaises(OSError, accelerator.read_table, self.exe, 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
