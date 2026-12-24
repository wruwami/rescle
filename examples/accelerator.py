# -*- coding: utf-8 -*-
"""Show or change the keyboard shortcuts (accelerator table) of an exe/dll.

Show a table:      python accelerator.py app.exe 1
Change a shortcut: python accelerator.py app.exe 1 40001 Ctrl+Shift+S

1 is the ID of the accelerator table and 40001 the command ID of the shortcut.
Work on a copy: the file is changed in place. Tables identified by a name
instead of a number are not supported.
"""
from __future__ import print_function

import ctypes
import ctypes.wintypes as wt
import struct
import sys

import rescle

LANG = 1033  # language of the resource (English, US)
RT_ACCELERATOR = 9

# flags of an entry
FVIRTKEY, FSHIFT, FCONTROL, FALT, LAST = 0x01, 0x04, 0x08, 0x10, 0x80
MODIFIERS = [(u'Ctrl', FCONTROL), (u'Shift', FSHIFT), (u'Alt', FALT)]

# virtual-key codes; letters and digits are their own code.
KEYS = {u'Enter': 0x0D, u'Esc': 0x1B, u'Space': 0x20, u'Insert': 0x2D, u'Delete': 0x2E}
KEYS.update((u'F%d' % n, 0x6F + n) for n in range(1, 25))
KEYS.update((c, ord(c)) for c in u'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789')
KEY_NAMES = dict((code, name) for name, code in KEYS.items())

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
kernel32.LoadLibraryExW.argtypes = [wt.LPCWSTR, wt.HANDLE, wt.DWORD]
kernel32.LoadLibraryExW.restype = wt.HMODULE
kernel32.FreeLibrary.argtypes = [wt.HMODULE]
kernel32.FindResourceExW.argtypes = [wt.HMODULE, ctypes.c_void_p, ctypes.c_void_p, wt.WORD]
kernel32.FindResourceExW.restype = ctypes.c_void_p
kernel32.SizeofResource.argtypes = [wt.HMODULE, ctypes.c_void_p]
kernel32.SizeofResource.restype = wt.DWORD
kernel32.LoadResource.argtypes = [wt.HMODULE, ctypes.c_void_p]
kernel32.LoadResource.restype = ctypes.c_void_p
kernel32.LockResource.argtypes = [ctypes.c_void_p]
kernel32.LockResource.restype = ctypes.c_void_p


def read_table(path, table_id):
    """Return the table as a list of [flags, key, command ID]."""
    module = kernel32.LoadLibraryExW(path, None, 2)  # LOAD_LIBRARY_AS_DATAFILE
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        res = kernel32.FindResourceExW(module, RT_ACCELERATOR, table_id, LANG)
        if not res:
            raise ctypes.WinError(ctypes.get_last_error())
        size = kernel32.SizeofResource(module, res)
        data = ctypes.string_at(kernel32.LockResource(kernel32.LoadResource(module, res)), size)
    finally:
        kernel32.FreeLibrary(module)

    # each entry is 4 WORDs: flags, key, command ID, padding
    entries = []
    for offset in range(0, len(data) - 7, 8):
        flags, key, command, _ = struct.unpack_from('<4H', data, offset)
        entries.append([flags & ~LAST, key, command])
        if flags & LAST:
            break
    return entries


def write_table(path, table_id, entries):
    """Replace the whole table."""
    data = b''
    for i, (flags, key, command) in enumerate(entries):
        if i == len(entries) - 1:
            flags |= LAST
        data += struct.pack('<4H', flags, key, command, 0)
    # '#9' means resource type number 9.
    return rescle.ResourceUpdater.UpdateRaw(
        path, LANG, u'#%d' % RT_ACCELERATOR, table_id, data, len(data), False)


def parse_shortcut(text):
    """'Ctrl+S' -> (flags, key)"""
    names = text.split(u'+')
    flags = FVIRTKEY
    for name in names[:-1]:
        flags |= dict(MODIFIERS)[name]
    return flags, KEYS[names[-1]]


def format_shortcut(flags, key):
    names = [name for name, flag in MODIFIERS if flags & flag]
    if flags & FVIRTKEY:
        names.append(KEY_NAMES.get(key, u'VK 0x%02X' % key))
    else:
        names.append(u'character 0x%02X' % key)
    return u'+'.join(names)


def main(args):
    if len(args) not in (2, 4):
        print(__doc__)
        return 2
    path, table_id = u'' + args[0], int(args[1])
    entries = read_table(path, table_id)

    if len(args) == 4:
        command = int(args[2])
        try:
            flags, key = parse_shortcut(u'' + args[3])
        except KeyError as e:
            print('unknown key: %s' % e)
            return 1
        matches = [entry for entry in entries if entry[2] == command]
        if len(matches) != 1:
            print('%d shortcuts have command ID %d; need exactly 1' % (len(matches), command))
            return 1
        matches[0][:2] = [flags, key]
        if not write_table(path, table_id, entries):
            print('could not write %s' % path)
            return 1
        entries = read_table(path, table_id)

    for flags, key, command in entries:
        print('%5d  %s' % (command, format_shortcut(flags, key)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
