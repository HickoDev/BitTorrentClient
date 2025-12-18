"""Metainfo (.torrent file) parser."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from .bencode import bdecode, bencode


class MetainfoError(ValueError):
    """Invalid torrent metainfo"""
    pass


@dataclass(frozen=True)
class TorrentFileSpec:
    """File in torrent"""
    path_segments: list[str]
    length: int


@dataclass(frozen=True)
class TorrentMeta:
    """Torrent metadata"""
    infohash: bytes
    announce: str | None
    announce_list: list[list[str]]
    name: str
    piece_length: int
    piece_hashes: list[bytes]
    files: list[TorrentFileSpec]
    total_length: int


def parse_torrent(torrent_path: str | Path) -> TorrentMeta:
    """Parse .torrent file"""
    with open(torrent_path, 'rb') as f:
        return parse_torrent_data(f.read())


def parse_torrent_data(raw_data: bytes) -> TorrentMeta:
    """Parse bencoded torrent data"""
    torrent_dict = bdecode(raw_data)
    if not isinstance(torrent_dict, dict) or b'info' not in torrent_dict:
        raise MetainfoError("Invalid torrent structure")
    
    info_dict = torrent_dict[b'info']
    if not isinstance(info_dict, dict):
        raise MetainfoError("Invalid info dict")
    
    # Compute infohash
    infohash = hashlib.sha1(bencode(info_dict)).digest()
    
    # Extract fields
    announce = _get_str(torrent_dict, b'announce')
    announce_list = _get_announce_list(torrent_dict)
    name = _get_str(info_dict, b'name', required=True)
    piece_length = _get_int(info_dict, b'piece length', required=True)
    piece_hashes = _get_pieces(info_dict)
    files = _get_files(info_dict, name)
    
    return TorrentMeta(
        infohash=infohash,
        announce=announce,
        announce_list=announce_list,
        name=name,
        piece_length=piece_length,
        piece_hashes=piece_hashes,
        files=files,
        total_length=sum(f.length for f in files)
    )


def _get_str(d: dict, key: bytes, required=False) -> str | None:
    """Extract string field"""
    if key not in d:
        if required:
            raise MetainfoError(f"Missing {key.decode()}")
        return None
    val = d[key]
    if not isinstance(val, bytes):
        raise MetainfoError(f"{key.decode()} must be bytes")
    return val.decode('utf-8', errors='replace')


def _get_int(d: dict, key: bytes, required=False) -> int | None:
    """Extract integer field"""
    if key not in d:
        if required:
            raise MetainfoError(f"Missing {key.decode()}")
        return None
    val = d[key]
    if not isinstance(val, int):
        raise MetainfoError(f"{key.decode()} must be int")
    if val <= 0:
        raise MetainfoError(f"{key.decode()} must be positive")
    return val


def _get_announce_list(d: dict) -> list[list[str]]:
    """Extract announce-list"""
    if b'announce-list' not in d:
        return []
    al = d[b'announce-list']
    if not isinstance(al, list):
        return []
    result = []
    for tier in al:
        if isinstance(tier, list):
            tier_urls = [url.decode('utf-8', errors='replace') for url in tier if isinstance(url, bytes)]
            if tier_urls:
                result.append(tier_urls)
    return result


def _get_pieces(info: dict) -> list[bytes]:
    """Extract piece hashes"""
    if b'pieces' not in info:
        raise MetainfoError("Missing pieces")
    pieces = info[b'pieces']
    if not isinstance(pieces, bytes) or len(pieces) % 20 != 0:
        raise MetainfoError("Invalid pieces")
    return [pieces[i:i+20] for i in range(0, len(pieces), 20)]


def _get_files(info: dict, name: str) -> list[TorrentFileSpec]:
    """Extract file list"""
    # Multi-file mode
    if b'files' in info:
        if not isinstance(info[b'files'], list):
            raise MetainfoError("Invalid files")
        files = []
        for f in info[b'files']:
            if not isinstance(f, dict) or b'length' not in f or b'path' not in f:
                raise MetainfoError("Invalid file entry")
            if not isinstance(f[b'path'], list):
                raise MetainfoError("Invalid path")
            path = [p.decode('utf-8', errors='replace') if isinstance(p, bytes) else str(p) 
                   for p in f[b'path']]
            files.append(TorrentFileSpec([name] + path, f[b'length']))
        return files
    
    # Single-file mode
    if b'length' not in info:
        raise MetainfoError("Missing length")
    return [TorrentFileSpec([name], info[b'length'])]


def format_infohash(infohash: bytes) -> str:
    """Format infohash as hex string"""
    return infohash.hex()


def format_size(size_bytes: int) -> str:
    """Format byte size as human-readable string"""
    units = ['B', 'KB', 'MB', 'GB', 'TB']
    size = float(size_bytes)
    
    for unit in units:
        if size < 1024.0:
            return f'{size:.2f} {unit}'
        size /= 1024.0
    
    return f'{size:.2f} PB'
