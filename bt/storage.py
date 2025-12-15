"""Multi-file storage manager for BitTorrent downloads.

Handles writing downloaded pieces to disk with proper file boundary handling.
All files are treated as a single contiguous address space, where pieces may
span multiple files.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .metainfo import TorrentFileSpec


class StorageError(Exception):
    """Raised when storage operations fail"""
    pass


@dataclass(frozen=True)
class FileEntry:
    """File entry with global offset information"""
    path_segments: list[str]  # Path components (e.g., ["root", "dir", "file.txt"])
    length: int               # File size in bytes
    start: int                # Inclusive global offset where file starts
    end: int                  # Exclusive global offset where file ends


def build_file_layout(files: List[TorrentFileSpec]) -> List[FileEntry]:
    """
    Build file layout with global offsets from torrent file specs.
    
    Args:
        files: List of file specifications from torrent metadata
        
    Returns:
        List of FileEntry objects with computed global offsets
        
    Raises:
        StorageError: If file list is invalid
    """
    if not files:
        raise StorageError("File list cannot be empty")
    
    layout = []
    current_offset = 0
    
    for file_spec in files:
        if file_spec.length < 0:
            raise StorageError(f"Invalid file length: {file_spec.length}")
        
        entry = FileEntry(
            path_segments=file_spec.path_segments,
            length=file_spec.length,
            start=current_offset,
            end=current_offset + file_spec.length
        )
        layout.append(entry)
        current_offset += file_spec.length
    
    return layout


def validate_path_segments(path_segments: list[str]) -> None:
    """
    Validate path segments for security (no traversal, no absolute paths).
    
    Args:
        path_segments: List of path components
        
    Raises:
        StorageError: If path is unsafe
    """
    if not path_segments:
        raise StorageError("Path cannot be empty")
    
    for segment in path_segments:
        if not segment:
            raise StorageError("Path segment cannot be empty")
        
        if segment == '..':
            raise StorageError("Path traversal not allowed (..)") 
        
        if segment == '.':
            raise StorageError("Current directory reference not allowed (.)")
        
        # Check for absolute path indicators
        if segment.startswith('/') or segment.startswith('\\'):
            raise StorageError(f"Absolute path not allowed: {segment}")
        
        # Windows drive letters
        if len(segment) >= 2 and segment[1] == ':':
            raise StorageError(f"Drive letter not allowed: {segment}")
        
        # Check for null bytes
        if '\x00' in segment:
            raise StorageError("Null byte in path not allowed")


def safe_join_path(base_dir: str, path_segments: list[str]) -> Path:
    """
    Safely join path segments under base directory.
    
    Args:
        base_dir: Base directory path
        path_segments: List of path components
        
    Returns:
        Resolved Path object
        
    Raises:
        StorageError: If resulting path escapes base directory
    """
    validate_path_segments(path_segments)
    
    base = Path(base_dir).resolve()
    
    # Join all segments
    target = base
    for segment in path_segments:
        target = target / segment
    
    # Resolve to absolute path
    target = target.resolve()
    
    # Ensure target is under base directory
    try:
        target.relative_to(base)
    except ValueError:
        raise StorageError(f"Path escapes base directory: {target}")
    
    return target


def preallocate_files(layout: List[FileEntry], base_dir: str) -> None:
    """
    Create directory structure and preallocate files to their final sizes.
    
    Args:
        layout: File layout with entries to create
        base_dir: Base output directory
        
    Raises:
        StorageError: If file creation fails
    """
    base_path = Path(base_dir)
    
    # Create base directory if it doesn't exist
    try:
        base_path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise StorageError(f"Failed to create base directory: {e}")
    
    for entry in layout:
        file_path = safe_join_path(base_dir, entry.path_segments)
        
        # Create parent directories
        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            raise StorageError(f"Failed to create directory {file_path.parent}: {e}")
        
        # Create and preallocate file
        try:
            with open(file_path, 'wb') as f:
                if entry.length > 0:
                    # Seek to last byte and write to preallocate space
                    f.seek(entry.length - 1)
                    f.write(b'\x00')
        except OSError as e:
            raise StorageError(f"Failed to create file {file_path}: {e}")


def write_at_global_offset(layout: List[FileEntry], base_dir: str, offset: int, data: bytes) -> None:
    """
    Write data at a global offset, potentially spanning multiple files.
    
    Args:
        layout: File layout describing file boundaries
        base_dir: Base output directory
        offset: Global byte offset to start writing at
        data: Data to write
        
    Raises:
        StorageError: If write operation fails
    """
    if not data:
        return  # Nothing to write
    
    data_len = len(data)
    data_end = offset + data_len
    data_pos = 0
    
    # Find files that overlap with [offset, offset + len(data))
    for entry in layout:
        # Skip files that don't overlap with our write range
        if entry.end <= offset or entry.start >= data_end:
            continue
        
        # Calculate overlap region
        write_start = max(offset, entry.start)
        write_end = min(data_end, entry.end)
        write_len = write_end - write_start
        
        # Calculate file-local offset
        file_offset = write_start - entry.start
        
        # Extract portion of data for this file
        data_offset = write_start - offset
        chunk = data[data_offset:data_offset + write_len]
        
        # Write to file
        file_path = safe_join_path(base_dir, entry.path_segments)
        try:
            with open(file_path, 'r+b') as f:
                f.seek(file_offset)
                f.write(chunk)
        except OSError as e:
            raise StorageError(f"Failed to write to {file_path}: {e}")


def read_at_global_offset(layout: List[FileEntry], base_dir: str, offset: int, length: int) -> bytes:
    """
    Read data from a global offset, potentially spanning multiple files.
    
    Args:
        layout: File layout describing file boundaries
        base_dir: Base output directory
        offset: Global byte offset to start reading from
        length: Number of bytes to read
        
    Returns:
        Read data as bytes
        
    Raises:
        StorageError: If read operation fails
    """
    if length == 0:
        return b''
    
    result = bytearray()
    data_end = offset + length
    
    # Find files that overlap with [offset, offset + length)
    for entry in layout:
        # Skip files that don't overlap with our read range
        if entry.end <= offset or entry.start >= data_end:
            continue
        
        # Calculate overlap region
        read_start = max(offset, entry.start)
        read_end = min(data_end, entry.end)
        read_len = read_end - read_start
        
        # Calculate file-local offset
        file_offset = read_start - entry.start
        
        # Read from file
        file_path = safe_join_path(base_dir, entry.path_segments)
        try:
            with open(file_path, 'rb') as f:
                f.seek(file_offset)
                chunk = f.read(read_len)
                if len(chunk) != read_len:
                    raise StorageError(f"Unexpected EOF in {file_path}")
                result.extend(chunk)
        except OSError as e:
            raise StorageError(f"Failed to read from {file_path}: {e}")
    
    if len(result) != length:
        raise StorageError(f"Read size mismatch: expected {length}, got {len(result)}")
    
    return bytes(result)


class TorrentStorage:
    """
    High-level storage manager for a torrent download.
    """
    
    def __init__(self, files: List[TorrentFileSpec], base_dir: str, piece_length: int):
        """
        Initialize storage manager.
        
        Args:
            files: List of files from torrent metadata
            base_dir: Base directory for download
            piece_length: Piece size in bytes
        """
        self.layout = build_file_layout(files)
        self.base_dir = base_dir
        self.piece_length = piece_length
        self.total_length = sum(entry.length for entry in self.layout)
        
    def preallocate(self) -> None:
        """Create directory structure and preallocate all files"""
        preallocate_files(self.layout, self.base_dir)
    
    def write_piece(self, piece_index: int, data: bytes) -> None:
        """
        Write a complete piece at the appropriate offset.
        
        Args:
            piece_index: Zero-based piece index
            data: Piece data to write
        """
        offset = piece_index * self.piece_length
        write_at_global_offset(self.layout, self.base_dir, offset, data)
    
    def read_piece(self, piece_index: int, actual_length: int | None = None) -> bytes:
        """
        Read a complete piece from storage.
        
        Args:
            piece_index: Zero-based piece index
            actual_length: Actual piece length (for last piece which may be shorter)
            
        Returns:
            Piece data
        """
        offset = piece_index * self.piece_length
        
        if actual_length is None:
            # Calculate length (handle last piece)
            remaining = self.total_length - offset
            length = min(self.piece_length, remaining)
        else:
            length = actual_length
        
        return read_at_global_offset(self.layout, self.base_dir, offset, length)
    
    def write_block(self, piece_index: int, block_offset: int, data: bytes) -> None:
        """
        Write a block within a piece.
        
        Args:
            piece_index: Zero-based piece index
            block_offset: Offset within the piece
            data: Block data to write
        """
        global_offset = piece_index * self.piece_length + block_offset
        write_at_global_offset(self.layout, self.base_dir, global_offset, data)
