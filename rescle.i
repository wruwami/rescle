%module rescle

%include <cwstring.i>

typedef unsigned short WORD;
typedef unsigned int UINT;

%{
#include <stdio.h>
#include <tchar.h>
#include <windows.h>
#include "rescle.h"
%}


%exception ResourceUpdater::UpdateRaw {
	$action
	if ( PyErr_Occurred() ) SWIG_fail;
}

class ResourceUpdater {
public:
	ResourceUpdater();
	~ResourceUpdater();
public:
	bool Load( const wchar_t* filename );
	bool ChangeVersionString( const WORD languageId, const wchar_t* name, const wchar_t* value );
	bool ChangeString( WORD languageId, UINT id, const wchar_t* value );
	bool ChangeVersionProductVersion( const WORD languageId, const UINT id, const WORD v1, const WORD v2, const WORD v3, const WORD v4 );
	bool ChangeVersionFileVersion( const WORD languageId, const UINT id, const WORD v1, const WORD v2, const WORD v3, const WORD v4 );
	bool Commit();
public:
	static bool GetResourcePointer( const HMODULE& hModule, const WORD& languageId, const int& id, const wchar_t* type, void*& data, size_t& dataSize );
};

// Takes data as bytes (or any buffer); None deletes the resource.
// Type "#9" means the numeric type 9: UpdateResource, unlike FindResource, would take it as a name.
%extend ResourceUpdater {
	static bool UpdateRaw( const wchar_t* filename, const WORD& languageId, const wchar_t* type, const UINT& id, PyObject* data, const size_t& dataSize, const bool& deleteOld ) {
		if ( type != NULL && type[0] == L'#' ) {
			unsigned int number = 0;
			const wchar_t* p = type + 1;
			while ( *p >= L'0' && *p <= L'9' && number <= 0xFFFF ) {
				number = number * 10 + ( *p++ - L'0' );
			}
			if ( *p != L'\0' || number == 0 || number > 0xFFFF ) {
				PyErr_SetString( PyExc_ValueError, "a type starting with # must be a number from #1 to #65535" );
				return false;
			}
			type = MAKEINTRESOURCEW( static_cast<WORD>( number ) );
		}
		if ( data == Py_None ) {
			return ResourceUpdater::UpdateRaw( filename, languageId, type, id, NULL, 0, deleteOld );
		}
		Py_buffer view;
		if ( PyObject_GetBuffer( data, &view, PyBUF_SIMPLE ) != 0 ) {
			return false;
		}
		bool result = false;
		if ( dataSize > static_cast<size_t>( view.len ) ) {
			PyErr_SetString( PyExc_ValueError, "dataSize is larger than data" );
		} else {
			result = ResourceUpdater::UpdateRaw( filename, languageId, type, id, view.buf, dataSize, deleteOld );
		}
		PyBuffer_Release( &view );
		return result;
	}
}
