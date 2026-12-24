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
import struct
import sys
import tempfile
import time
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

kernel32.BeginUpdateResourceW.argtypes = [wt.LPCWSTR, wt.BOOL]
kernel32.BeginUpdateResourceW.restype = wt.HANDLE
kernel32.UpdateResourceW.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, wt.WORD, ctypes.c_void_p, wt.DWORD]
kernel32.EndUpdateResourceW.argtypes = [wt.HANDLE, wt.BOOL]
kernel32.FindResourceExW.argtypes = [wt.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wt.WORD]
kernel32.FindResourceExW.restype = ctypes.c_void_p
kernel32.SizeofResource.argtypes = [wt.HMODULE, ctypes.c_void_p]
kernel32.LoadResource.argtypes = [wt.HMODULE, ctypes.c_void_p]
kernel32.LoadResource.restype = ctypes.c_void_p
kernel32.LockResource.argtypes = [ctypes.c_void_p]
kernel32.LockResource.restype = ctypes.c_void_p

LOAD_LIBRARY_AS_DATAFILE = 0x2
RT_VERSION = 16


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


def query_string(buf, name, block=BLOCK):
    ptr = ctypes.c_void_p()
    length = wt.UINT()
    key = u'\\StringFileInfo\\%s\\%s' % (block, name)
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


def pad(data):
    return data + b'\0' * (-len(data) % 4)


def node(key, value=b'', children=(), text=True, count=None):
    """Serialize one VERSIONINFO node; text values are counted in characters."""
    body = pad(b'\0' * 6 + (key + u'\0').encode('utf-16-le')) + value
    for child in children:
        body = pad(body) + child
    if count is None:
        count = len(value) // 2 if text else len(value)
    return struct.pack('<HHH', len(body), count, int(text)) + body[6:]


def string(name, value):
    return node(name, (value + u'\0').encode('utf-16-le'))


def string_table(block, **strings):
    return node(block, children=[string(k, strings[k]) for k in sorted(strings)])


def string_file_info(*tables):
    return node(u'StringFileInfo', children=tables)


def var_file_info(*translations):
    value = b''.join(struct.pack('<HH', *t) for t in translations)
    return node(u'VarFileInfo', children=[node(u'Translation', value, text=False)])


def version_info(*children):
    fixed = struct.pack('<13I', 0xFEEF04BD, 0x10000, 0, 1, 0, 1, 0x3F, 0, 4, 1, 0, 0, 0)
    return node(u'VS_VERSION_INFO', fixed, children, text=False)


def shorten(data):
    """Older versions of rescle wrote the padded length minus 2."""
    data = pad(data)
    return struct.pack('<H', len(data) - 2) + data[2:]


def write_version_resource(path, data):
    # A virus scanner can hold a freshly written exe open for a moment.
    for delay in (0.1, 0.5, 1, 0):
        try:
            return try_write_version_resource(path, data)
        except OSError:
            if not delay:
                raise
            time.sleep(delay)


def try_write_version_resource(path, data):
    handle = kernel32.BeginUpdateResourceW(path, False)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    ok = kernel32.UpdateResourceW(handle, RT_VERSION, 1, LANG, data, len(data))
    if not kernel32.EndUpdateResourceW(handle, not ok) or not ok:
        raise ctypes.WinError(ctypes.get_last_error())


def read_version_resource(path):
    module = kernel32.LoadLibraryExW(path, None, LOAD_LIBRARY_AS_DATAFILE)
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        res = kernel32.FindResourceExW(module, RT_VERSION, 1, LANG)
        size = kernel32.SizeofResource(module, res)
        return ctypes.string_at(kernel32.LockResource(kernel32.LoadResource(module, res)), size)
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

    def check_round_trip(self, data):
        write_version_resource(self.exe, data)
        self.edit(lambda ru: None)
        self.assertEqual(read_version_resource(self.exe), data)

    def test_commit_keeps_rc_output_identical(self):
        before = read_version_resource(self.exe)
        self.edit(lambda ru: None)
        self.assertEqual(read_version_resource(self.exe), before)

    def test_keeps_empty_string_with_padded_key(self):
        data = version_info(string_file_info(node(BLOCK, children=[
            node(u'OLESelfRegister'), string(u'ProductName', u'p')])))
        self.check_round_trip(data)
        self.assertEqual(query_string(read_version_info(self.exe), u'OLESelfRegister'), u'')

    def test_round_trip_multiple_string_tables(self):
        self.check_round_trip(version_info(
            string_file_info(string_table(u'040904b0', CompanyName=u'english', ProductName=u'p'),
                             string_table(u'041204b0', CompanyName=u'\ud55c\uad6d\uc5b4')),
            var_file_info((0x409, 1200), (0x412, 1200))))

    def test_round_trip_var_file_info_first(self):
        self.check_round_trip(version_info(
            var_file_info((0x409, 1200)),
            string_file_info(string_table(BLOCK, CompanyName=u'c'))))

    def test_round_trip_without_var_file_info(self):
        self.check_round_trip(version_info(string_file_info(string_table(BLOCK, CompanyName=u'c'))))

    def test_round_trip_without_children(self):
        self.check_round_trip(version_info())

    def test_change_string_with_multiple_string_tables(self):
        # The table matching the language is changed even when it is not the first one.
        write_version_resource(self.exe, version_info(
            string_file_info(string_table(u'041204b0', CompanyName=u'korean', ProductName=u'pk'),
                             string_table(u'040904b0', CompanyName=u'english', ProductName=u'pe'),
                             string_table(u'040904e4', CompanyName=u'english ansi')),
            var_file_info((0x412, 1200), (0x409, 1200), (0x409, 1252))))
        self.edit(lambda ru: self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'a longer value')))

        info = read_version_info(self.exe)
        self.assertEqual(query_string(info, u'CompanyName', u'041204b0'), u'korean')
        self.assertEqual(query_string(info, u'ProductName', u'041204b0'), u'pk')
        self.assertEqual(query_string(info, u'CompanyName', u'040904b0'), u'a longer value')
        self.assertEqual(query_string(info, u'ProductName', u'040904b0'), u'pe')
        self.assertEqual(query_string(info, u'CompanyName', u'040904e4'), u'a longer value')

    def test_change_string_in_language_neutral_table(self):
        write_version_resource(self.exe, version_info(
            string_file_info(string_table(u'000004b0', CompanyName=u'neutral')),
            var_file_info((0, 1200))))
        self.edit(lambda ru: self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'changed')))
        self.assertEqual(query_string(read_version_info(self.exe), u'CompanyName', u'000004b0'), u'changed')

    def test_reads_files_written_by_older_rescle(self):
        table = shorten(string_table(BLOCK, CompanyName=u'abcd', ProductName=u'abc'))
        write_version_resource(self.exe, version_info(
            shorten(string_file_info(table)), var_file_info((0x409, 1200))))
        self.edit(lambda ru: self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'new')))
        info = read_version_info(self.exe)
        self.assertEqual(query_string(info, u'CompanyName'), u'new')
        self.assertEqual(query_string(info, u'ProductName'), u'abc')

    def test_reads_empty_strings_written_by_older_rescle(self):
        empty = node(u'Comments')
        self.assertEqual(len(empty) % 4, 0)  # nothing but the key's NUL is cut off
        for comments in (empty, shorten(empty[:2] + b'\xff\xff' + empty[4:])):
            for strings in ([string(u'CompanyName', u'co'), comments], [comments, string(u'CompanyName', u'co')]):
                table = shorten(node(BLOCK, children=strings))
                write_version_resource(self.exe, version_info(
                    shorten(string_file_info(table)), var_file_info((0x409, 1200))))
                self.edit(lambda ru: self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'new')))
                info = read_version_info(self.exe)
                self.assertEqual(query_string(info, u'CompanyName'), u'new')
                self.assertEqual(query_string(info, u'Comments'), u'')

    def test_keeps_strings_with_unusual_value_lengths(self):
        # Some tools leave the NUL out of the length, count bytes, or use the binary type.
        for text in (u'4.3.4400.0', u'abcdef', u'abc'):
            value = (text + u'\0').encode('utf-16-le')
            for kwargs in (dict(count=len(text)), dict(count=0), dict(count=len(value)),
                           dict(count=len(text) + 1, text=False)):
                write_version_resource(self.exe, version_info(string_file_info(node(BLOCK, children=[
                    node(u'ProductVersion', value, **kwargs), string(u'CompanyName', u'co')]))))
                self.edit(lambda ru: self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'new')))
                info = read_version_info(self.exe)
                self.assertEqual(query_string(info, u'ProductVersion'), text, kwargs)
                self.assertEqual(query_string(info, u'CompanyName'), u'new')

    def test_load_rejects_zero_length_string(self):
        middle = string(u'CompanyName', u'c')
        data = version_info(string_file_info(node(BLOCK, children=[
            string(u'A', u'a'), middle, string(u'B', u'b')])))
        write_version_resource(self.exe, data.replace(middle, b'\0\0' + middle[2:]))
        self.assertFalse(rescle.ResourceUpdater().Load(self.exe))

    def test_load_rejects_broken_lengths(self):
        good = version_info(string_file_info(string_table(BLOCK, CompanyName=u'c')))
        child = len(pad(version_info()))  # offset of StringFileInfo
        for length in (0, 3, 0xFFFF):
            write_version_resource(self.exe, good[:child] + struct.pack('<H', length) + good[child + 2:])
            self.assertFalse(rescle.ResourceUpdater().Load(self.exe), length)

    def test_commit_rejects_too_large_version_info(self):
        ru = rescle.ResourceUpdater()
        self.assertTrue(ru.Load(self.exe))
        self.assertTrue(ru.ChangeVersionString(LANG, u'CompanyName', u'x' * 40000))
        before = read_version_resource(self.exe)
        self.assertFalse(ru.Commit())
        self.assertEqual(read_version_resource(self.exe), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
