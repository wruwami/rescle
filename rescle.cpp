#include "rescle.h"
#include <assert.h>
#include <atlstr.h>

#pragma pack(push,1)
typedef struct _VS_VERSION_HEADER {
	WORD wLength;
	WORD wKeyLength;
	WORD wType;
} VS_VERSION_HEADER;
#pragma pack(pop)

#pragma pack(push,1)
typedef struct _VS_VERSION_STRING {
	VS_VERSION_HEADER Header;
	WCHAR szKey[1];
} VS_VERSION_STRING;
#pragma pack(pop)

#pragma pack(push,1)
typedef struct _VS_VERSION_ROOT_INFO {
	WCHAR szKey[16];
	WORD  Padding1[1];
	VS_FIXEDFILEINFO Info;
} VS_VERSION_ROOT_INFO;
#pragma pack(pop)

#pragma pack(push,1)
typedef struct _VS_VERSION_ROOT {
	VS_VERSION_HEADER Header;
	VS_VERSION_ROOT_INFO Info;
} VS_VERSION_ROOT;
#pragma pack(pop)

struct Translate
{
    WORD wLanguage;
    WORD wCodePage;
};

unsigned short roundUp( const unsigned short& value, const unsigned short& modula = 4 ) {
	return value + ( ( value % modula > 0 ) ? ( modula - value % modula ) : 0 );
}

size_t align4( const size_t& value ) {
	return ( value + 3 ) & ~static_cast<size_t>( 3 );
}

unsigned short VersionStampValue::GetLength( const bool& rounding ) const {
	unsigned short bytes = sizeof(VS_VERSION_HEADER);
	bytes += static_cast<unsigned short>( szKey.length() + 1 ) * sizeof(wchar_t);
	bytes += static_cast<unsigned short>( Data.size() );
	return rounding ? roundUp( bytes, 4 ) : bytes;
}

ResourceUpdater::ResourceUpdater() : hModule( NULL ) {
}

ResourceUpdater::~ResourceUpdater() {
	if ( hModule != NULL ) {
		FreeLibrary( hModule );
		hModule = NULL;
	}
}

bool ResourceUpdater::Load( const TCHAR* filename ) {
	hModule = LoadLibraryEx( filename, NULL, DONT_RESOLVE_DLL_REFERENCES | LOAD_LIBRARY_AS_DATAFILE );
	if ( hModule == NULL ) {
		return false;
	}

	this->filename = filename;

	EnumResourceNames( hModule, RT_STRING, OnEnumResourceName, reinterpret_cast<LONG_PTR>( this ) );
	EnumResourceNames( hModule, RT_VERSION, OnEnumResourceName, reinterpret_cast<LONG_PTR>( this ) );

	for ( VersionStampMap::iterator i = versionStampMap.begin(); i != versionStampMap.end(); i++ ) {
		for ( VersionStampTable::iterator j = i->second.begin(); j != i->second.end(); j++ ) {
			void* data = NULL;
			size_t dataSize = 0;
			if ( ! GetResourcePointer( hModule, i->first, j->first, RT_VERSION, data, dataSize ) ) {
				return false;
			}
			if ( ! Deserialize( data, dataSize, j->second ) ) {
				return false;
			}
		}
	}

	// Load Strings
	for ( StringTableMap::iterator i = stringTableMap.begin(); i != stringTableMap.end(); i++ ) {
		for ( StringTable::iterator j = i->second.begin(); j != i->second.end(); j++ ) {
			for ( size_t k = 0; k < 16; k++ ) {
				CStringW buf;
				buf.LoadString( hModule, j->first * 16 + k, i->first );
				j->second.push_back( buf.GetBuffer() );
			}
		}
	}

	return true;
}

bool ResourceUpdater::ChangeVersionString( const WORD& languageId, const WCHAR* name, const WCHAR* value ) {
	if ( versionStampMap.find( languageId ) == versionStampMap.end() ) {
		return false;
	}

	VersionStampTable& table = versionStampMap[ languageId ];

	std::wstring nameStr( name );

	for ( VersionStampTable::iterator i = table.begin(); i != table.end(); i++ ) {
		for ( VersionStampValues::iterator j = i->second.begin(); j != i->second.end(); j++ ) {
			if ( j->szKey == nameStr ) {
				std::wstring valueStr( value );
				size_t sizeWithoutNull = ( valueStr.size() + 0 ) * 2; // not null-terminated.
				size_t sizeWithNull = roundUp( ( valueStr.size() + 1 ) * 2 ); // null-terminated.
				j->Data.resize( sizeWithNull );
				memset( &(j->Data[0]), 0, j->Data.size() );
				memcpy( &(j->Data[0]), &valueStr[0], sizeWithoutNull );
				return true;
			}
		}
	}
	return false;
}

bool ResourceUpdater::ChangeVersionString( const WCHAR* name, const WCHAR* value ) {
	if ( versionStampMap.size() != 1 ) {
		return false;
	} else {
		return ChangeVersionString( versionStampMap.begin()->first, name, value );
	}
}

bool ResourceUpdater::ChangeVersionProductVersion( const WORD& languageId, const UINT& id, const WORD& v1, const WORD& v2, const WORD& v3, const WORD& v4 ) {
	VS_FIXEDFILEINFO* root = GetFixedFileInfo( languageId, id );
	if ( root == NULL ) {
		return false;
	}

	root->dwProductVersionMS = static_cast<DWORD>( v1 ) << 16 | v2;
	root->dwProductVersionLS = static_cast<DWORD>( v3 ) << 16 | v4;

	return true;
}

bool ResourceUpdater::ChangeVersionFileVersion( const WORD& languageId, const UINT& id, const WORD& v1, const WORD& v2, const WORD& v3, const WORD& v4 ) {
	VS_FIXEDFILEINFO* root = GetFixedFileInfo( languageId, id );
	if ( root == NULL ) {
		return false;
	}

	root->dwFileVersionMS = static_cast<DWORD>( v1 ) << 16 | v2;
	root->dwFileVersionLS = static_cast<DWORD>( v3 ) << 16 | v4;
	return true;
}

VS_FIXEDFILEINFO* ResourceUpdater::GetFixedFileInfo( const WORD& languageId, const UINT& id ) {
	VersionStampMap::iterator i = versionStampMap.find( languageId );
	if ( i == versionStampMap.end() ) {
		return NULL;
	}

	VersionStampTable::iterator j = i->second.find( id );
	if ( j == i->second.end() || j->second.empty() ) {
		return NULL;
	}

	std::vector<char>& data = j->second[0].Data;
	if ( data.size() < sizeof(VS_FIXEDFILEINFO) ) {
		return NULL;
	}

	return reinterpret_cast<VS_FIXEDFILEINFO*>( &data[0] );
}

bool ResourceUpdater::ChangeString( const WORD& languageId, const UINT& id, const WCHAR* value ) {
	if ( stringTableMap.find( languageId ) == stringTableMap.end() ) {
		return false;
	}

	StringTable& table = stringTableMap[ languageId ];

	UINT blockId = id / 16;
	if ( table.find( blockId ) == table.end() ) {
		return false;
	}

	assert( table[ blockId ].size() == 16 );
	UINT blockIndex = id % 16;
	table[ blockId ][ blockIndex ] = value;

	return true;
}

bool ResourceUpdater::ChangeString( const UINT& id, const WCHAR* value ) {
	if ( stringTableMap.size() != 1 ) {
		return false;
	} else {
		return ChangeString( stringTableMap.begin()->first, id, value );
	}
}

bool ResourceUpdater::Commit() {

	if ( hModule == NULL ) {
		return false;
	}
	FreeLibrary( hModule );
	hModule = NULL;

	ScopedResoueceUpdater ru( filename.c_str(), false );
	if ( ru.Get() == NULL ) {
		return false;
	}

	// update version info.
	for ( VersionStampMap::iterator i = versionStampMap.begin(); i != versionStampMap.end(); i++ ) {
		for ( VersionStampTable::iterator j = i->second.begin(); j != i->second.end(); j++ ) {
			std::vector<char> out;
			WORD lang = i->first;
			UINT id = j->first;
			if ( ! SerializeVersionInfo( j->second, out ) ) {
				return false;
			}

			Translate* t = (Translate*) &j->second[ j->second.size() - 1].Data[0];	
			if ( ! UpdateResource
				( ru.Get()
				, RT_VERSION
				, MAKEINTRESOURCE( j->first )
				, i->first
				, &out[0], static_cast<DWORD>( out.size() ) ) ) {
				
				return false;
			}
		}
	}

	// update string table.
	for ( StringTableMap::iterator i = stringTableMap.begin(); i != stringTableMap.end(); i++ ) {
		for ( StringTable::iterator j = i->second.begin(); j != i->second.end(); j++ ) {
			std::vector<char> stringTableBuffer;
			if ( ! SerializeStringTable( j->second, j->first, stringTableBuffer ) ) {
				return false;
			}

			if ( ! UpdateResource
				( ru.Get()
				, RT_STRING
				, MAKEINTRESOURCE( j->first + 1 )
				, i->first
				, &stringTableBuffer[0], static_cast<DWORD>( stringTableBuffer.size() ) ) ) {

				return false;
			}
		}
	}

	return ru.Commit();
}

bool ResourceUpdater::GetResourcePointer( const HMODULE& hModule, const WORD& languageId, const int& id, const TCHAR* type, void*& data, size_t& dataSize ) {
	if ( ! IS_INTRESOURCE( id ) ) {
		return false;
	}

	HRSRC hRsrc = FindResourceEx( hModule, type, MAKEINTRESOURCE( id ), languageId );
	if ( hRsrc == NULL ) {
		return false;
	}

	DWORD size = SizeofResource( hModule, hRsrc );
	if ( size == 0 ) {
		return false;
	}
	
	HGLOBAL hGlobal = LoadResource( hModule, hRsrc );
	if ( hGlobal == NULL ) {
		return false;
	}

	void* p = LockResource( hGlobal );
	if ( p == NULL ) {
		return false;
	}

	dataSize = static_cast<size_t>( size );
	data = p;
	return true;
}

// static
bool ResourceUpdater::UpdateRaw
( const TCHAR* filename
, const WORD& languageId
, const TCHAR* type
, const UINT& id
, const void* data
, const size_t& dataSize
, const bool& deleteOld ) {
	
	ScopedResoueceUpdater ru( filename, deleteOld );
	if ( ru.Get() == NULL ) {
		return false;
	}

	if ( UpdateResource( ru.Get(), type, MAKEINTRESOURCE( id ), languageId, const_cast<void*>( data ), static_cast<DWORD>( dataSize ) ) ) {
		return ru.Commit();
	} else {
		return false;
	}
}

bool ResourceUpdater::Deserialize( const void* data, const size_t& dataSize, VersionStampValues& values ) {
	const unsigned char* pTop = reinterpret_cast<const unsigned char*>( data );

	// 4 byte alignment
	for ( size_t i = 0; i < dataSize; ) {
		if ( dataSize - i < sizeof(VS_VERSION_HEADER) ) {
			break; // trailing padding
		}
		const VS_VERSION_STRING* entry = reinterpret_cast<const VS_VERSION_STRING*>( pTop + i );

		size_t bytes = 0;
		if ( entry->Header.wType == 0 ) {
			bytes = entry->Header.wKeyLength;
		} else if ( entry->Header.wKeyLength > 0 ) {
			bytes = roundUp( entry->Header.wKeyLength * sizeof(wchar_t) ); // unicode 16.
		} else {
			bytes = entry->Header.wKeyLength;
		}

		// key must be NUL-terminated inside the resource.
		i += sizeof(VS_VERSION_HEADER);
		const size_t maxKeyChars = ( dataSize - i ) / sizeof(wchar_t);
		const size_t keyChars = wcsnlen( entry->szKey, maxKeyChars );
		if ( keyChars == maxKeyChars ) {
			return false;
		}
		i += ( keyChars + 1 ) * sizeof(wchar_t); // unicode 16.

		VersionStampValue h;
		if ( bytes > 0 ) {
			const size_t valueOffset = align4( i );
			if ( valueOffset > dataSize || bytes > dataSize - valueOffset ) {
				return false;
			}
			h.Data.resize( bytes );
			memcpy( &h.Data[0], pTop + valueOffset, bytes );
		}
		i = align4( i + bytes );

		h.wOffset = 0;
		h.wLength = 0;
		h.wKeyLength = 0;
		h.wType = 0;
		h.szKey.assign( entry->szKey, keyChars );
		values.push_back( h );
	}
	return true;
}

bool ResourceUpdater::SerializeVersionInfo( VersionStampValues& values, std::vector<char>& out ) {
	// expects: VS_VERSIONINFO, StringFileInfo, StringTable, (strings...), VarFileInfo, Translation.
	if ( values.size() < 5 ) {
		return false;
	}

	// set type.
	for ( size_t i = 1; i < values.size() - 1; i++ ) {
		values[i].wType = 1;
	}

	// calc offset all.
	// calc tree size.
	unsigned short rootSize = 0;
	for ( size_t i = 0; i < values.size(); i++ ) {
		values[i].wOffset = rootSize;
		rootSize += values[i].GetLength();
	}
	
	unsigned short stringFileInfoSize = values[values.size() - 2].wOffset - values[1].wOffset - 2;
	unsigned short localeSize = values[values.size() - 2].wOffset - values[2].wOffset - 2;
	unsigned short verFileInfoSize = rootSize - values[values.size() - 2].wOffset;

	// set length
	values[0].wLength = rootSize;
	values[1].wLength = stringFileInfoSize;
	values[2].wLength = localeSize;
	for ( size_t i = 3; i < values.size() - 2; i++ ) {
		// wValueLength counts the characters of the value including its terminating NUL,
		// as rc.exe writes it; Data may carry extra padding after the NUL.
		const size_t maxChars = values[i].Data.size() / sizeof(wchar_t);
		size_t chars = 0;
		if ( maxChars > 0 ) {
			chars = wcsnlen( reinterpret_cast<const wchar_t*>( &values[i].Data[0] ), maxChars );
			if ( chars < maxChars ) {
				chars++; // NUL
			}
		}
		values[i].wKeyLength = static_cast<unsigned short>( chars );

		// wLength covers header, key, padding and value, but not the padding after the value.
		const unsigned short headerAndKey = roundUp( static_cast<unsigned short>( sizeof(VS_VERSION_HEADER) + ( values[i].szKey.size() + 1 ) * sizeof(wchar_t) ) );
		values[i].wLength = headerAndKey + static_cast<unsigned short>( chars * sizeof(wchar_t) );
	}
	values[values.size() - 2].wLength = verFileInfoSize;
	values[values.size() - 1].wLength = roundUp( values[values.size() - 1].GetLength( false ) + values[values.size() - 1].wKeyLength );

	values[0].wKeyLength = static_cast<unsigned short>( values[0].Data.size() );
	values[values.size() - 1].wKeyLength = static_cast<unsigned short>( values[values.size() - 1].Data.size() );

	out.resize( values[0].wLength );

	unsigned short offset = 0;
	char* pTop = &out[0];
	char* pDst = pTop;
	for ( size_t i = 0; i < values.size(); i++ ) {
		offset = values[i].wOffset;
		pDst = pTop + offset;
		// copy 6 bytes.
		{
			unsigned short bytes = sizeof(VS_VERSION_HEADER);
			char* pSrc = (char*) &(values[i].wLength);
			memcpy( pDst, pSrc, bytes );
			offset += bytes;
			pDst += bytes;
			pSrc += bytes;

			// copy key.
			bytes = static_cast<unsigned short>( values[i].szKey.size() + 1 ) * sizeof(wchar_t);
			memcpy( pDst, &values[i].szKey[0], bytes );
			offset += bytes;

			// padding
			offset = roundUp( offset );
		}

		pDst = pTop + offset;
		if ( values[i].Data.size() > 0 ) {
			memcpy( pDst, &values[i].Data[0], values[i].Data.size() );
		}
	}
	return true;
}

bool ResourceUpdater::SerializeStringTable( const StringValues& values, const UINT& blockId, std::vector<char>& out ) {
	// calc total size.
	// string table is pascal string list.
	size_t size = 0;
	for ( size_t i = 0; i < 16; i++ ) {
		size += sizeof(WORD);
		size += values[ i ].length() * sizeof(WCHAR);
	}

	out.resize( size );

	// write.
	char* pDst = &out[0];
	for ( size_t i = 0; i < 16; i++ ) {
		WORD length = static_cast<WORD>( values[ i ].length() );
		memcpy( pDst, &length, sizeof(length) );
		pDst += sizeof(WORD);
		
		if ( length > 0 ) {
			WORD bytes = length * sizeof(WCHAR);
			memcpy( pDst, values[ i ].c_str(), bytes );
			pDst += bytes;
		}
	}

	return true;
}

// static
BOOL CALLBACK ResourceUpdater::OnEnumResourceLanguage( HANDLE hModule, LPCTSTR lpszType, LPCTSTR lpszName, WORD wIDLanguage, LONG_PTR lParam ) {
	ResourceUpdater* instance = reinterpret_cast<ResourceUpdater*>( lParam );
	if ( IS_INTRESOURCE( lpszName ) && IS_INTRESOURCE( lpszType ) ) {
		// resource ids fit in a WORD; go through ULONG_PTR so this is also valid on x64.
		UINT type1 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( lpszType ) );
		UINT type2 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( RT_VERSION ) );
		UINT type3 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( RT_STRING ) );
		UINT name = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( lpszName ) );
		if ( type1 == type2 ) {
			instance->versionStampMap[ wIDLanguage ][ name ].resize( 0 );
		} else if ( type1 == type3 ) {
			instance->stringTableMap[ wIDLanguage ][ name - 1 ].resize( 0 );
		}
	}
	return TRUE;
}

// static
BOOL CALLBACK ResourceUpdater::OnEnumResourceName( HMODULE hModule, LPCTSTR lpszType, LPTSTR lpszName, LONG_PTR lParam ) {
	EnumResourceLanguages( hModule, lpszType, lpszName, (ENUMRESLANGPROC) OnEnumResourceLanguage, lParam );
	return TRUE;
}

ScopedResoueceUpdater::ScopedResoueceUpdater( const TCHAR* filename, const bool& deleteOld )
: handle( NULL )
, commited( false ) {
	handle = BeginUpdateResource( filename, deleteOld ? TRUE : FALSE );
}

ScopedResoueceUpdater::~ScopedResoueceUpdater() {
	if ( ! commited ) {
		EndUpdate( false );
	}
}

HANDLE ScopedResoueceUpdater::Get() const {
	return handle;
}

bool ScopedResoueceUpdater::Commit() {
	commited = true;
	return EndUpdate( true );
}

bool ScopedResoueceUpdater::EndUpdate( const bool& doesCommit ) {
	BOOL fDiscard = doesCommit ? FALSE : TRUE;
	BOOL bResult = EndUpdateResource( handle, fDiscard );
	DWORD e = GetLastError();
	return bResult ? true : false;
}
