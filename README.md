# rescle
Automatically exported from code.google.com/p/rescle

Command line resource editor for Windows PE format file.

- Rescle(RESource Command Line Editor) is not a resource compiler, but powerful tool for Windows application developers.

## Purpose
Customize resources without rebuilding, e.g. for multi-distribution products.

## Features
You can edit resources in x86/x64 PE files (EXE/DLL/OCX..):

- Version Information
- String Table
- Manifest
- Icon
- Bitmap
- Cursor
- Any Binary

## Limitations
- works on Windows only
- no command line interface yet; use it from Python (see `update.py`)
- cannot change binary resources that share an id but differ in language
- digitally signed PE files are not supported
- VERSIONINFO resources with more than one StringTable are not supported

## Sample

Resources can be edited from a Python script (see [`update.py`](update.py)):

```python
# -*- coding: utf-8 -*-
import sys
import rescle

ru = rescle.ResourceUpdater()

if ru.Load(sys.argv[1]):
    lang_id = 1033

    string_id = 103
    ru.ChangeString(lang_id, string_id, u'your string.')

    ru.ChangeVersionString(lang_id, u'CompanyName',     u'your company.')
    ru.ChangeVersionString(lang_id, u'FileDescription', u'your file desc.')
    ru.ChangeVersionString(lang_id, u'ProductName',     u'your product name')

    version_id = 1
    ru.ChangeVersionFileVersion(lang_id, version_id, 1, 2, 3, 4)
    ru.ChangeVersionProductVersion(lang_id, version_id, 9, 10, 11, 12)

    ru.Commit()
```

Each version component may be 0-65535.

# Setup
Install from source 

```
python setup.py build_ext 
python setup.py build 
python setup.py install
```

# Run
```
python update.py your.exe
```
