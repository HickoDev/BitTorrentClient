"""Multi-file storage for BitTorrent downloads."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .metainfo import TorrentFileSpec


class StorageError(Exception):
    """Storage operation failure"""
    pass


@dataclass(frozen=True)
class FileEntry:
    """File with global offset"""
    path_segments: list[str]
    length: int
    start: int  # Inclusive
    end: int    # Exclusive


def build_file_layout(files: List[TorrentFileSpec]) -> List[FileEntry]:
    """Build file layout with global offsets."""
    if not files:
        raise StorageError("No files")
    
    layout, offset = [], 0
    for f in files:
        if f.length < 0:
            raise StorageError(f"Invalid length: {f.length}")
        layout.append(FileEntry(f.path_segments, f.length, offset, offset + f.length))
        offset += f.length
    return layout


def safe_join_path(base_dir: str, segments: list[str]) -> Path:
    """Safely join path segments."""
    if not segments or any(not s or s in ('..', '.') or '\x00' in s for s in segments):
        raise StorageError("Invalid path")
    
    base = Path(base_dir).resolve()
    target = base
    for s in segments:
        target = target / s
    target = target.resolve()
    
    try:
        target.relative_to(base)
    except ValueError:
        raise StorageError("Path escape attempt")
    
    return target


def preallocate_files(layout: List[FileEntry], base_dir: str) -> None:
    """Create directories and preallocate files."""
    Path(base_dir).mkdir(parents=True, exist_ok=True)
    
    for entry in layout:
        path = safe_join_path(base_dir, entry.path_segments)
        path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(path, 'wb') as f:
            if entry.length > 0:
                f.seek(entry.length - 1)
                f.write(b'\x00')


def write_at_global_offset(layout: List[FileEntry], base_dir: str, offset: int, data: bytes) -> None:
    """Write data at global offset, spanning files if needed."""
    if not data:
        return
    
    data_end = offset + len(data)
    
    for entry in layout:
        if entry.end <= offset or entry.start >= data_end:
            continue
        
        write_start = max(offset, entry.start)
        write_end = min(data_end, entry.end)
        file_offset = write_start - entry.start
        data_offset = write_start - offset
        chunk = data[data_offset:data_offset + (write_end - write_start)]
        
        path = safe_join_path(base_dir, entry.path_segments)
        with open(path, 'r+b') as f:
            f.seek(file_offset)
            f.write(chunk)


def read_at_global_offset(layout: List[FileEntry], base_dir: str, offset: int, length: int) -> bytes:
    """Read data from global offset, spanning files if needed."""
    if length == 0:
        return b''
    
    result = bytearray()
    data_end = offset + length
    
    for entry in layout:
        if entry.end <= offset or entry.start >= data_end:
            continue
        
        read_start = max(offset, entry.start)
        read_end = min(data_end, entry.end)
        file_offset = read_start - entry.start
        read_len = read_end - read_start
        
        path = safe_join_path(base_dir, entry.path_segments)
        with open(path, 'rb') as f:
            f.seek(file_offset)
            chunk = f.read(read_len)
            if len(chunk) != read_len:
                raise StorageError("Unexpected EOF")
            result.extend(chunk)
    
    if len(result) != length:
        raise StorageError(f"Read mismatch: {len(result)} != {length}")
    
    return bytes(result)


class TorrentStorage:
    """Storage manager for torrents."""
    
    def __init__(self, files: List[TorrentFileSpec], base_dir: str, piece_length: int):
        self.layout = build_file_layout(files)
        self.base_dir = base_dir
        self.piece_length = piece_length
        self.total_length = sum(e.length for e in self.layout)
        
    def preallocate(self) -> None:
        """Create directories and preallocate files"""
        preallocate_files(self.layout, self.base_dir)
    
    def write_piece(self, piece_index: int, data: bytes) -> None:
        """Write complete piece"""
        write_at_global_offset(self.layout, self.base_dir, piece_index * self.piece_length, data)
    
    def read_piece(self, piece_index: int, actual_length: int | None = None) -> bytes:
        """Read complete piece"""
        offset = piece_index * self.piece_length
        length = actual_length or min(self.piece_length, self.total_length - offset)
        return read_at_global_offset(self.layout, self.base_dir, offset, length)
    
    def write_block(self, piece_index: int, block_offset: int, data: bytes) -> None:
        """Write block within piece"""
        write_at_global_offset(self.layout, self.base_dir, 
                              piece_index * self.piece_length + block_offset, data)
