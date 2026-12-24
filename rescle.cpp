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

static size_t roundUp( const size_t& value, const size_t& modula = 4 ) {
	return value + ( ( value % modula > 0 ) ? ( modula - value % modula ) : 0 );
}

// VS_VERSION_INFO(0) > StringFileInfo(1) > StringTable(2) > string(3)
static const int MAX_VERSION_DEPTH = 3;

static bool IsZero( const char* begin, const char* end ) {
	for ( ; begin < end; begin++ ) {
		if ( *begin != 0 ) {
			return false;
		}
	}
	return true;
}

// Reads the value of a string. Tools disagree on its length (without the NUL, or in bytes), so when
// valueSize does not cover a NUL-terminated text, take everything up to the end of the node.
static void ReadStringValue( const char* begin, const char* end, const size_t& valueSize, VersionStampValue& node ) {
	const size_t size = end - begin;
	if ( node.wType == 0 ) {
		node.Data.assign( begin, end );
		return;
	}
	if ( valueSize >= sizeof(wchar_t) && valueSize <= size
		&& IsZero( begin + valueSize - sizeof(wchar_t), end ) ) {
		node.Data.assign( begin, begin + valueSize );
		return;
	}
	size_t used = size / sizeof(wchar_t) * sizeof(wchar_t);
	while ( used > 0 && IsZero( begin + used - sizeof(wchar_t), begin + used ) ) {
		used -= sizeof(wchar_t);
	}
	if ( used > 0 ) {
		node.Data.assign( begin, begin + used );
		node.Data.resize( used + sizeof(wchar_t) ); // NUL
	}
}

// Reads the node at pTop + offset, which must fit before end. next receives the offset where the node ends.
static bool ReadVersionNode( const char* pTop, const size_t& dataSize, const size_t& offset, const size_t& end, const int& depth, VersionStampValue& node, size_t& next ) {
	VS_VERSION_HEADER header;
	if ( end - offset < sizeof(header) ) {
		return false;
	}
	memcpy( &header, pTop + offset, sizeof(header) );
	if ( header.wLength < sizeof(header) ) {
		return false;
	}

	size_t nodeEnd = offset + header.wLength;
	if ( nodeEnd > end ) {
		// The root may claim more than the resource holds, and older versions of rescle wrote
		// StringFileInfo and StringTable 2 bytes short. Anything else is broken.
		if ( depth > 0 && nodeEnd - end > 3 ) {
			return false;
		}
		nodeEnd = end;
	}

	size_t pos = offset + sizeof(header);
	const wchar_t* key = reinterpret_cast<const wchar_t*>( pTop + pos );
	// Older versions of rescle also cut the NUL off the key of an empty string.
	size_t keyEnd = nodeEnd + sizeof(wchar_t) < dataSize ? nodeEnd + sizeof(wchar_t) : dataSize;
	size_t keyMax = ( keyEnd - pos ) / sizeof(wchar_t);
	size_t keyLength = wcsnlen( key, keyMax );
	if ( keyLength == keyMax ) {
		return false; // key is not NUL-terminated
	}
	node.wType = depth == 0 ? 0 : header.wType; // the root holds a VS_FIXEDFILEINFO.
	node.szKey.assign( key, keyLength );
	pos = roundUp( pos + ( keyLength + 1 ) * sizeof(wchar_t) );

	// wKeyLength is the value length: characters for text, bytes for binary.
	size_t valueSize = header.wKeyLength;
	if ( node.wType != 0 ) {
		valueSize *= sizeof(wchar_t);
	}
	if ( depth == MAX_VERSION_DEPTH ) {
		if ( pos < nodeEnd ) {
			ReadStringValue( pTop + pos, pTop + nodeEnd, valueSize, node );
		}
	} else if ( valueSize > 0 && pos < nodeEnd ) {
		if ( valueSize > nodeEnd - pos ) {
			if ( node.wType == 0 ) {
				return false;
			}
			// some tools count text in bytes.
			valueSize = ( nodeEnd - pos ) / sizeof(wchar_t) * sizeof(wchar_t);
		}
		node.Data.assign( pTop + pos, pTop + pos + valueSize );
		pos += valueSize;
	}

	if ( depth < MAX_VERSION_DEPTH ) {
		for ( pos = roundUp( pos ); pos < nodeEnd && nodeEnd - pos >= sizeof(header); pos = roundUp( pos ) ) {
			WORD childLength = 0;
			memcpy( &childLength, pTop + pos, sizeof(childLength) );
			if ( childLength == 0 ) {
				if ( ! IsZero( pTop + pos, pTop + nodeEnd ) ) {
					return false;
				}
				break; // trailing padding
			}
			node.Children.push_back( VersionStampValue() );
			size_t childEnd = 0;
			if ( ! ReadVersionNode( pTop, dataSize, pos, nodeEnd, depth + 1, node.Children.back(), childEnd ) ) {
				return false;
			}
			pos = childEnd;
		}
	}

	next = nodeEnd;
	return true;
}

// Appends the node to out. Lengths are cut to WORD here; SerializeVersionInfo rejects a tree that is too large.
static void WriteVersionNode( const VersionStampValue& node, std::vector<char>& out ) {
	out.resize( roundUp( out.size() ) );
	const size_t offset = out.size();

	VS_VERSION_HEADER header;
	out.resize( offset + sizeof(header) );

	const char* key = reinterpret_cast<const char*>( node.szKey.c_str() );
	out.insert( out.end(), key, key + ( node.szKey.length() + 1 ) * sizeof(wchar_t) );
	out.resize( roundUp( out.size() ) ); // even without a value: VerQueryValue does not find the string otherwise.
	out.insert( out.end(), node.Data.begin(), node.Data.end() );

	for ( size_t i = 0; i < node.Children.size(); i++ ) {
		WriteVersionNode( node.Children[i], out );
	}

	header.wLength = static_cast<WORD>( out.size() - offset );
	header.wKeyLength = static_cast<WORD>( node.wType != 0 ? node.Data.size() / sizeof(wchar_t) : node.Data.size() );
	header.wType = node.wType;
	memcpy( &out[offset], &header, sizeof(header) );
}

// Changes the string in one StringTable.
static bool ChangeStringInTable( VersionStampValue& table, const std::wstring& name, const std::wstring& value ) {
	for ( size_t i = 0; i < table.Children.size(); i++ ) {
		VersionStampValue& entry = table.Children[i];
		if ( entry.szKey == name ) {
			const char* text = reinterpret_cast<const char*>( value.c_str() );
			entry.wType = 1;
			entry.Data.assign( text, text + ( value.length() + 1 ) * sizeof(wchar_t) ); // null-terminated, as rc.exe writes it.
			return true;
		}
	}
	return false;
}

// The first 4 of the 8 hex digits in a StringTable key are its language.
static bool IsTableOfLanguage( const VersionStampValue& table, const WORD& languageId ) {
	return table.szKey.length() == 8 && wcstoul( table.szKey.substr( 0, 4 ).c_str(), NULL, 16 ) == languageId;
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

	for ( VersionStampTable::iterator i = table.begin(); i != table.end(); i++ ) {
		VersionStampValues& infos = i->second.Children;
		bool hasLanguage = false;
		bool changed = false;

		// change every StringTable of the language (there is one per code page).
		for ( size_t j = 0; j < infos.size(); j++ ) {
			if ( infos[j].szKey != L"StringFileInfo" ) {
				continue;
			}
			for ( size_t k = 0; k < infos[j].Children.size(); k++ ) {
				if ( IsTableOfLanguage( infos[j].Children[k], languageId ) ) {
					hasLanguage = true;
					changed = ChangeStringInTable( infos[j].Children[k], name, value ) || changed;
				}
			}
		}

		// The table's language can differ from the resource's (e.g. 000004b0): use the first table with the name.
		for ( size_t j = 0; j < infos.size() && ! hasLanguage && ! changed; j++ ) {
			if ( infos[j].szKey != L"StringFileInfo" ) {
				continue;
			}
			for ( size_t k = 0; k < infos[j].Children.size() && ! changed; k++ ) {
				changed = ChangeStringInTable( infos[j].Children[k], name, value );
			}
		}

		if ( changed ) {
			return true;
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
	if ( versionStampMap.find( languageId ) == versionStampMap.end() ) {
		return false;
	}

	VersionStampTable& table = versionStampMap[ languageId ];
	if ( table.find( id ) == table.end() || table[id].Data.size() < sizeof(VS_FIXEDFILEINFO) ) {
		return false;
	}

	VS_FIXEDFILEINFO* root = (VS_FIXEDFILEINFO*) &(table[id].Data[0]);
	
	root->dwProductVersionMS = static_cast<DWORD>( v1 ) << 16 | v2;
	root->dwProductVersionLS = static_cast<DWORD>( v3 ) << 16 | v4;

	return true;
}

bool ResourceUpdater::ChangeVersionFileVersion( const WORD& languageId, const UINT& id, const WORD& v1, const WORD& v2, const WORD& v3, const WORD& v4 ) {
	if ( versionStampMap.find( languageId ) == versionStampMap.end() ) {
		return false;
	}

	VersionStampTable& table = versionStampMap[ languageId ];
	if ( table.find( id ) == table.end() || table[id].Data.size() < sizeof(VS_FIXEDFILEINFO) ) {
		return false;
	}

	VS_FIXEDFILEINFO* root = (VS_FIXEDFILEINFO*) &(table[id].Data[0]);
	
	root->dwFileVersionMS = static_cast<DWORD>( v1 ) << 16 | v2;
	root->dwFileVersionLS = static_cast<DWORD>( v3 ) << 16 | v4;
	return true;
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
			if ( ! SerializeVersionInfo( j->second, out ) ) {
				return false;
			}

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

bool ResourceUpdater::Deserialize( const void* data, const size_t& dataSize, VersionStampValue& root ) {
	root = VersionStampValue();
	size_t next = 0;
	return ReadVersionNode( static_cast<const char*>( data ), dataSize, 0, dataSize, 0, root, next );
}

bool ResourceUpdater::SerializeVersionInfo( const VersionStampValue& root, std::vector<char>& out ) {
	out.clear();
	WriteVersionNode( root, out );
	return out.size() <= 0xFFFF; // wLength is a WORD.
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
		UINT type1 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( lpszType ) );
		UINT type2 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( RT_VERSION ) );
		UINT type3 = static_cast<UINT>( reinterpret_cast<ULONG_PTR>( RT_STRING ) );
		if ( type1 == type2 ) {
			instance->versionStampMap[ wIDLanguage ][ static_cast<UINT>( reinterpret_cast<ULONG_PTR>( lpszName ) ) ] = VersionStampValue();
		} else if ( type1 == type3 ) {
			instance->stringTableMap[ wIDLanguage ][ static_cast<UINT>( reinterpret_cast<ULONG_PTR>( lpszName ) ) - 1 ].resize( 0 );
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
	return bResult ? true : false;
}
