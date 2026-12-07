%module rescle

// Convert a Python unicode (or, on Python 2, byte) string to a NUL-terminated
// wchar_t buffer. The buffer is declared as a typemap local so it lives for the
// whole wrapper call, and is released in the matching freearg typemap.
%typemap(in) wchar_t const * (wchar_t* wbuf = 0, PyObject* wtmp = 0) {
	if ( PyUnicode_Check( $input ) ) {
		wtmp = $input;
		Py_INCREF( wtmp );
%#if PY_MAJOR_VERSION < 3
	} else if ( PyString_Check( $input ) ) {
		wtmp = PyUnicode_FromObject( $input );
		if ( wtmp == NULL ) {
			SWIG_fail;
		}
%#endif
	} else {
		SWIG_exception_fail( SWIG_TypeError, "Expected unicode string." );
	}

%#if PY_MAJOR_VERSION >= 3
	wbuf = PyUnicode_AsWideCharString( wtmp, NULL );
	if ( wbuf == NULL ) {
		SWIG_fail;
	}
%#else
	{
		Py_ssize_t len = PyUnicode_GetSize( wtmp );
		wbuf = (wchar_t*) PyMem_Malloc( ( len + 1 ) * sizeof(wchar_t) );
		if ( wbuf == NULL ) {
			PyErr_NoMemory();
			SWIG_fail;
		}
		Py_ssize_t i = PyUnicode_AsWideChar( (PyUnicodeObject*) wtmp, wbuf, len );
		if ( i < 0 ) {
			SWIG_fail;
		}
		wbuf[i] = 0;
	}
%#endif
	$1 = wbuf;
}

%typemap(freearg) wchar_t const * {
	PyMem_Free( wbuf$argnum );
	Py_XDECREF( wtmp$argnum );
}

// Let SWIG apply its standard (range-checked) integer conversions.
typedef unsigned short WORD;
typedef unsigned int UINT;

%{
#include <stdio.h>
#include <tchar.h>
#include <windows.h>
#include "rescle.h"
%}


class ResourceUpdater {
public:
	ResourceUpdater();
	~ResourceUpdater();
public:
	bool Load( const wchar_t* filename );
	bool ChangeVersionString( const WORD languageId, const wchar_t* name, const wchar_t* value );
	bool ChangeString( WORD languageId, UINT id, const wchar_t* value );
	bool ChangeVersionProductVersion( const WORD languageId, const UINT id, const unsigned char& v1, const unsigned char& v2, const unsigned char& v3, const unsigned char& v4 );
	bool ChangeVersionFileVersion( const WORD languageId, const UINT id, const unsigned char& v1, const unsigned char& v2, const unsigned char& v3, const unsigned char& v4 );
	bool Commit();
public:
	static bool UpdateRaw( const wchar_t* filename, const WORD& languageId, const wchar_t* type, const UINT& id, const void* data, const size_t& dataSize, const bool& deleteOld );
	static bool GetResourcePointer( const HMODULE& hModule, const WORD& languageId, const int& id, const wchar_t* type, void*& data, size_t& dataSize );
};
