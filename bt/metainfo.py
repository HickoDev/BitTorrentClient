"""Metainfo parsing for .torrent files.

This module parses .torrent files and computes the infohash,
which is the SHA-1 hash of the bencoded info dictionary.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .bencode import bdecode, bencode, BencodeError


class MetainfoError(ValueError):
    """Raised when torrent metainfo is invalid"""
    pass


@dataclass(frozen=True)
class TorrentFileSpec:
    """Specification for a single file in a torrent"""
    path_segments: list[str]  # e.g., ["root", "subdir", "file.txt"]
    length: int               # file size in bytes


@dataclass(frozen=True)
class TorrentMeta:
    """Parsed torrent metadata"""
    infohash: bytes                    # 20-byte SHA-1 hash
    announce: str | None               # primary tracker URL
    announce_list: list[list[str]]     # backup tracker tiers
    name: str                          # torrent name
    piece_length: int                  # bytes per piece
    piece_hashes: list[bytes]          # list of 20-byte SHA-1 hashes
    files: list[TorrentFileSpec]       # file structure
    total_length: int                  # total bytes across all files


def parse_torrent(torrent_path: str | Path) -> TorrentMeta:
    """
    Parse a .torrent file and extract metadata.
    
    Args:
        torrent_path: Path to the .torrent file
        
    Returns:
        TorrentMeta object with parsed metadata
        
    Raises:
        MetainfoError: If torrent file is invalid
        FileNotFoundError: If file doesn't exist
    """
    try:
        with open(torrent_path, 'rb') as f:
            raw_data = f.read()
    except IOError as e:
        raise MetainfoError(f"Failed to read torrent file: {e}")
    
    return parse_torrent_data(raw_data)


def parse_torrent_data(raw_data: bytes) -> TorrentMeta:
    """
    Parse raw bencoded torrent data.
    
    Args:
        raw_data: Raw bytes from .torrent file
        
    Returns:
        TorrentMeta object with parsed metadata
        
    Raises:
        MetainfoError: If torrent data is invalid
    """
    # Decode the torrent file
    try:
        torrent_dict = bdecode(raw_data)
    except BencodeError as e:
        raise MetainfoError(f"Failed to decode torrent: {e}")
    
    if not isinstance(torrent_dict, dict):
        raise MetainfoError("Torrent root must be a dictionary")
    
    # Extract and validate info dict
    if b'info' not in torrent_dict:
        raise MetainfoError("Missing 'info' dictionary")
    
    info_dict = torrent_dict[b'info']
    if not isinstance(info_dict, dict):
        raise MetainfoError("'info' must be a dictionary")
    
    # Compute infohash (critical: hash of bencoded info dict)
    info_bencoded = bencode(info_dict)
    infohash = hashlib.sha1(info_bencoded).digest()
    
    # Extract announce URLs
    announce = _extract_announce(torrent_dict)
    announce_list = _extract_announce_list(torrent_dict)
    
    # Parse info dictionary
    name = _extract_name(info_dict)
    piece_length = _extract_piece_length(info_dict)
    piece_hashes = _extract_piece_hashes(info_dict)
    files = _extract_files(info_dict, name)
    total_length = sum(f.length for f in files)
    
    return TorrentMeta(
        infohash=infohash,
        announce=announce,
        announce_list=announce_list,
        name=name,
        piece_length=piece_length,
        piece_hashes=piece_hashes,
        files=files,
        total_length=total_length
    )


def _extract_announce(torrent_dict: dict[bytes, Any]) -> str | None:
    """Extract primary announce URL"""
    if b'announce' not in torrent_dict:
        return None
    
    announce_bytes = torrent_dict[b'announce']
    if not isinstance(announce_bytes, bytes):
        raise MetainfoError("'announce' must be a byte string")
    
    try:
        return announce_bytes.decode('utf-8')
    except UnicodeDecodeError:
        raise MetainfoError("'announce' URL is not valid UTF-8")


def _extract_announce_list(torrent_dict: dict[bytes, Any]) -> list[list[str]]:
    """Extract announce-list (tiers of backup trackers)"""
    if b'announce-list' not in torrent_dict:
        return []
    
    announce_list = torrent_dict[b'announce-list']
    if not isinstance(announce_list, list):
        raise MetainfoError("'announce-list' must be a list")
    
    result = []
    for tier in announce_list:
        if not isinstance(tier, list):
            raise MetainfoError("Each announce-list tier must be a list")
        
        tier_urls = []
        for url_bytes in tier:
            if not isinstance(url_bytes, bytes):
                raise MetainfoError("Announce URLs must be byte strings")
            try:
                tier_urls.append(url_bytes.decode('utf-8'))
            except UnicodeDecodeError:
                raise MetainfoError("Announce URL is not valid UTF-8")
        
        if tier_urls:
            result.append(tier_urls)
    
    return result


def _extract_name(info_dict: dict[bytes, Any]) -> str:
    """Extract torrent name"""
    if b'name' not in info_dict:
        raise MetainfoError("Missing 'name' in info dict")
    
    name_bytes = info_dict[b'name']
    if not isinstance(name_bytes, bytes):
        raise MetainfoError("'name' must be a byte string")
    
    try:
        return name_bytes.decode('utf-8')
    except UnicodeDecodeError:
        # Fallback to latin-1 for weird names
        return name_bytes.decode('latin-1')


def _extract_piece_length(info_dict: dict[bytes, Any]) -> int:
    """Extract piece length"""
    if b'piece length' not in info_dict:
        raise MetainfoError("Missing 'piece length' in info dict")
    
    piece_length = info_dict[b'piece length']
    if not isinstance(piece_length, int):
        raise MetainfoError("'piece length' must be an integer")
    
    if piece_length <= 0:
        raise MetainfoError("'piece length' must be positive")
    
    return piece_length


def _extract_piece_hashes(info_dict: dict[bytes, Any]) -> list[bytes]:
    """Extract and split piece hashes"""
    if b'pieces' not in info_dict:
        raise MetainfoError("Missing 'pieces' in info dict")
    
    pieces_blob = info_dict[b'pieces']
    if not isinstance(pieces_blob, bytes):
        raise MetainfoError("'pieces' must be a byte string")
    
    # Each piece hash is exactly 20 bytes (SHA-1)
    if len(pieces_blob) % 20 != 0:
        raise MetainfoError(f"'pieces' length must be multiple of 20, got {len(pieces_blob)}")
    
    # Split into individual hashes
    piece_hashes = []
    for i in range(0, len(pieces_blob), 20):
        piece_hashes.append(pieces_blob[i:i+20])
    
    if not piece_hashes:
        raise MetainfoError("Torrent must have at least one piece")
    
    return piece_hashes


def _extract_files(info_dict: dict[bytes, Any], root_name: str) -> list[TorrentFileSpec]:
    """
    Extract file list, handling both single-file and multi-file modes.
    
    For single-file torrents: creates one file entry with the torrent name.
    For multi-file torrents: creates entries with [root_name] + path segments.
    """
    # Check for multi-file mode
    if b'files' in info_dict:
        return _extract_multi_file(info_dict, root_name)
    
    # Single-file mode
    if b'length' not in info_dict:
        raise MetainfoError("Single-file torrent missing 'length'")
    
    length = info_dict[b'length']
    if not isinstance(length, int):
        raise MetainfoError("'length' must be an integer")
    
    if length < 0:
        raise MetainfoError("'length' must be non-negative")
    
    return [TorrentFileSpec(path_segments=[root_name], length=length)]


def _extract_multi_file(info_dict: dict[bytes, Any], root_name: str) -> list[TorrentFileSpec]:
    """Extract file list for multi-file torrents"""
    files_list = info_dict[b'files']
    if not isinstance(files_list, list):
        raise MetainfoError("'files' must be a list")
    
    if not files_list:
        raise MetainfoError("'files' list cannot be empty")
    
    result = []
    for file_entry in files_list:
        if not isinstance(file_entry, dict):
            raise MetainfoError("Each file entry must be a dictionary")
        
        # Extract length
        if b'length' not in file_entry:
            raise MetainfoError("File entry missing 'length'")
        
        length = file_entry[b'length']
        if not isinstance(length, int):
            raise MetainfoError("File 'length' must be an integer")
        
        if length < 0:
            raise MetainfoError("File 'length' must be non-negative")
        
        # Extract path
        if b'path' not in file_entry:
            raise MetainfoError("File entry missing 'path'")
        
        path_list = file_entry[b'path']
        if not isinstance(path_list, list):
            raise MetainfoError("File 'path' must be a list")
        
        if not path_list:
            raise MetainfoError("File 'path' cannot be empty")
        
        # Decode path segments
        path_segments = [root_name]
        for segment_bytes in path_list:
            if not isinstance(segment_bytes, bytes):
                raise MetainfoError("Path segments must be byte strings")
            
            try:
                segment = segment_bytes.decode('utf-8')
            except UnicodeDecodeError:
                segment = segment_bytes.decode('latin-1')
            
            path_segments.append(segment)
        
        result.append(TorrentFileSpec(path_segments=path_segments, length=length))
    
    return result


def format_infohash(infohash: bytes) -> str:
    """Format infohash as hex string for display"""
    return infohash.hex()


def format_size(size_bytes: int) -> str:
    """Format byte size as human-readable string"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.2f} PB"
