# -*- coding: utf-8 -*-
"""End-to-end tests: edit a sample PE file with rescle and read it back
through the Windows API.

Needs the built extension (python setup.py build_ext --inplace) and the
path of the sample executable in RESCLE_SAMPLE_EXE.
"""
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import rescle  # noqa: E402

LANG = 1033
BLOCK = u'040904b0'

version = ctypes.WinDLL('version')
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
user32 = ctypes.WinDLL('user32')

version.GetFileVersionInfoSizeW.argtypes = [wt.LPCWSTR, ctypes.POINTER(wt.DWORD)]
version.GetFileVersionInfoW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]
version.VerQueryValueW.argtypes = [ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.UINT)]
kernel32.LoadLibraryExW.argtypes = [wt.LPCWSTR, wt.HANDLE, wt.DWORD]
kernel32.LoadLibraryExW.restype = wt.HMODULE
kernel32.FreeLibrary.argtypes = [wt.HMODULE]
user32.LoadStringW.argtypes = [wt.HINSTANCE, wt.UINT, wt.LPWSTR, ctypes.c_int]

LOAD_LIBRARY_AS_DATAFILE = 0x2


class VS_FIXEDFILEINFO(ctypes.Structure):
    _fields_ = [(name, wt.DWORD) for name in (
        'dwSignature', 'dwStrucVersion', 'dwFileVersionMS', 'dwFileVersionLS',
        'dwProductVersionMS', 'dwProductVersionLS', 'dwFileFlagsMask', 'dwFileFlags',
        'dwFileOS', 'dwFileType', 'dwFileSubtype', 'dwFileDateMS', 'dwFileDateLS')]


def read_version_info(path):
    size = version.GetFileVersionInfoSizeW(path, None)
    if not size:
        raise ctypes.WinError(ctypes.get_last_error())
    buf = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, buf):
        raise ctypes.WinError(ctypes.get_last_error())
    return buf


def query_string(buf, name):
    ptr = ctypes.c_void_p()
    length = wt.UINT()
    key = u'\\StringFileInfo\\%s\\%s' % (BLOCK, name)
    if not version.VerQueryValueW(buf, key, ctypes.byref(ptr), ctypes.byref(length)):
        return None
    return ctypes.wstring_at(ptr.value)


def query_fixed(buf):
    ptr = ctypes.c_void_p()
    length = wt.UINT()
    assert version.VerQueryValueW(buf, u'\\', ctypes.byref(ptr), ctypes.byref(length))
    return VS_FIXEDFILEINFO.from_address(ptr.value)


def split(ms, ls):
    return (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)


def load_string(path, string_id):
    module = kernel32.LoadLibraryExW(path, None, LOAD_LIBRARY_AS_DATAFILE)
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buf = ctypes.create_unicode_buffer(8192)
        n = user32.LoadStringW(module, string_id, buf, len(buf))
        return buf.value[:n]
    finally:
        kernel32.FreeLibrary(module)


class ResourceUpdaterTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.sample = os.environ.get('RESCLE_SAMPLE_EXE')
        if not cls.sample or not os.path.isfile(cls.sample):
            raise unittest.SkipTest('RESCLE_SAMPLE_EXE is not set')

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.exe = os.path.join(self.tmpdir, u'sample.exe')
        shutil.copy(self.sample, self.exe)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def edit(self, func):
        ru = rescle.ResourceUpdater()
        self.assertTrue(ru.Load(self.exe))
        func(ru)
        self.assertTrue(ru.Commit())
        del ru

    def test_load_missing_file(self):
        ru = rescle.ResourceUpdater()
        self.assertFalse(ru.Load(os.path.join(self.tmpdir, u'missing.exe')))

    def test_rejects_non_string(self):
        ru = rescle.ResourceUpdater()
        self.assertRaises(TypeError, ru.Load, 123)

    def test_commit_without_changes_keeps_resources(self):
        self.edit(lambda ru: None)
        info = read_version_info(self.exe)
        self.assertEqual(query_string(info, u'CompanyName'), u'original company')
        self.assertEqual(load_string(self.exe, 103), u'original string')

    def check_version_strings(self, values):
        def change(ru):
            for name, value in values.items():
                self.assertTrue(ru.ChangeVersionString(LANG, name, value), name)
        self.edit(change)

        info = read_version_info(self.exe)
        for name, value in values.items():
            self.assertEqual(query_string(info, name), value, name)
        self.assertEqual(query_string(info, u'FileVersion'), u'0.0.0.1')

    def test_change_version_strings(self):
        self.check_version_strings({
            u'CompanyName': u'your company.',
            u'FileDescription': u'\ud55c\uad6d\uc5b4, \u65e5\u672c\u8a9e, Unicode.',
            u'InternalName': u'odd',
        })

    def test_change_version_string_not_found(self):
        ru = rescle.ResourceUpdater()
        self.assertTrue(ru.Load(self.exe))
        self.assertFalse(ru.ChangeVersionString(LANG, u'NoSuchKey', u'v'))
        self.assertFalse(ru.ChangeVersionString(0x0412, u'CompanyName', u'v'))

    @unittest.expectedFailure  # one-character values read back empty; fixed in the next PR
    def test_change_short_version_strings(self):
        self.check_version_strings({
            u'ProductName': u'x',
            u'OriginalFilename': u'',
        })

    def check_fixed_versions(self, file_version, product_version):
        def change(ru):
            self.assertTrue(ru.ChangeVersionFileVersion(LANG, 1, *file_version))
            self.assertTrue(ru.ChangeVersionProductVersion(LANG, 1, *product_version))
            self.assertFalse(ru.ChangeVersionFileVersion(LANG, 99, *file_version))
        self.edit(change)

        fixed = query_fixed(read_version_info(self.exe))
        self.assertEqual(fixed.dwSignature, 0xFEEF04BD)
        self.assertEqual(split(fixed.dwFileVersionMS, fixed.dwFileVersionLS), file_version)
        self.assertEqual(split(fixed.dwProductVersionMS, fixed.dwProductVersionLS), product_version)

    def test_change_fixed_versions(self):
        self.check_fixed_versions((1, 2, 3, 4), (9, 10, 11, 12))

    @unittest.expectedFailure  # components are limited to 0-255; fixed in the next PR
    def test_change_fixed_versions_16bit(self):
        self.check_fixed_versions((256, 1000, 0, 1), (300, 65535, 0, 1000))

    def test_version_component_out_of_range(self):
        ru = rescle.ResourceUpdater()
        self.assertTrue(ru.Load(self.exe))
        self.assertRaises((OverflowError, TypeError, ValueError),
                          ru.ChangeVersionFileVersion, LANG, 1, 65536, 0, 0, 0)

    def test_change_string(self):
        long_value = u'0123456789' * 300  # longer than the old 1024-char buffer

        def change(ru):
            self.assertTrue(ru.ChangeString(LANG, 103, u'your string.'))
            self.assertTrue(ru.ChangeString(LANG, 102, long_value))
            self.assertFalse(ru.ChangeString(LANG, 5000, u'no such block'))
        self.edit(change)

        self.assertEqual(load_string(self.exe, 103), u'your string.')
        self.assertEqual(load_string(self.exe, 102), long_value)
        self.assertEqual(load_string(self.exe, 101), u'string one')


if __name__ == '__main__':
    unittest.main(verbosity=2)
