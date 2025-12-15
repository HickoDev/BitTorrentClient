"""Tests for storage module"""

import pytest
import tempfile
import shutil
from pathlib import Path

from bt.storage import (
    build_file_layout,
    validate_path_segments,
    safe_join_path,
    preallocate_files,
    write_at_global_offset,
    read_at_global_offset,
    TorrentStorage,
    FileEntry,
    StorageError
)
from bt.metainfo import TorrentFileSpec


class TestFileLayout:
    """Test file layout construction"""
    
    def test_single_file_layout(self):
        """Test layout for single file"""
        files = [TorrentFileSpec(path_segments=['file.txt'], length=1000)]
        layout = build_file_layout(files)
        
        assert len(layout) == 1
        assert layout[0].path_segments == ['file.txt']
        assert layout[0].length == 1000
        assert layout[0].start == 0
        assert layout[0].end == 1000
    
    def test_multi_file_layout(self):
        """Test layout for multiple files"""
        files = [
            TorrentFileSpec(path_segments=['file1.txt'], length=500),
            TorrentFileSpec(path_segments=['file2.txt'], length=1500),
            TorrentFileSpec(path_segments=['file3.txt'], length=1000)
        ]
        layout = build_file_layout(files)
        
        assert len(layout) == 3
        
        # file1: offset 0-500
        assert layout[0].start == 0
        assert layout[0].end == 500
        assert layout[0].length == 500
        
        # file2: offset 500-2000
        assert layout[1].start == 500
        assert layout[1].end == 2000
        assert layout[1].length == 1500
        
        # file3: offset 2000-3000
        assert layout[2].start == 2000
        assert layout[2].end == 3000
        assert layout[2].length == 1000
    
    def test_zero_length_file(self):
        """Test layout with zero-length file"""
        files = [
            TorrentFileSpec(path_segments=['empty.txt'], length=0),
            TorrentFileSpec(path_segments=['data.txt'], length=100)
        ]
        layout = build_file_layout(files)
        
        assert layout[0].start == 0
        assert layout[0].end == 0
        assert layout[1].start == 0
        assert layout[1].end == 100
    
    def test_empty_file_list_error(self):
        """Test error on empty file list"""
        with pytest.raises(StorageError, match="cannot be empty"):
            build_file_layout([])


class TestPathValidation:
    """Test path safety validation"""
    
    def test_valid_paths(self):
        """Test that valid paths are accepted"""
        validate_path_segments(['file.txt'])
        validate_path_segments(['folder', 'file.txt'])
        validate_path_segments(['a', 'b', 'c', 'deep.txt'])
        validate_path_segments(['file-with-dash.txt'])
        validate_path_segments(['file_with_underscore.txt'])
    
    def test_reject_parent_directory(self):
        """Test rejection of .. (parent directory)"""
        with pytest.raises(StorageError, match="traversal"):
            validate_path_segments(['..', 'etc', 'passwd'])
        
        with pytest.raises(StorageError, match="traversal"):
            validate_path_segments(['folder', '..', 'file.txt'])
    
    def test_reject_current_directory(self):
        """Test rejection of . (current directory)"""
        with pytest.raises(StorageError, match="Current directory"):
            validate_path_segments(['.', 'file.txt'])
    
    def test_reject_absolute_paths(self):
        """Test rejection of absolute paths"""
        with pytest.raises(StorageError, match="Absolute path"):
            validate_path_segments(['/etc/passwd'])
        
        with pytest.raises(StorageError, match="Absolute path"):
            validate_path_segments(['\\Windows\\System32'])
    
    def test_reject_drive_letters(self):
        """Test rejection of Windows drive letters"""
        with pytest.raises(StorageError, match="Drive letter"):
            validate_path_segments(['C:', 'Windows'])
        
        with pytest.raises(StorageError, match="Drive letter"):
            validate_path_segments(['D:', 'data'])
    
    def test_reject_empty_segments(self):
        """Test rejection of empty path segments"""
        with pytest.raises(StorageError, match="cannot be empty"):
            validate_path_segments(['folder', '', 'file.txt'])
        
        with pytest.raises(StorageError, match="cannot be empty"):
            validate_path_segments([])
    
    def test_reject_null_bytes(self):
        """Test rejection of null bytes in paths"""
        with pytest.raises(StorageError, match="Null byte"):
            validate_path_segments(['file\x00.txt'])


class TestSafeJoinPath:
    """Test safe path joining"""
    
    def test_safe_join(self):
        """Test safe joining of paths"""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = safe_join_path(tmpdir, ['folder', 'file.txt'])
            expected = Path(tmpdir).resolve() / 'folder' / 'file.txt'
            assert result == expected
    
    def test_prevent_escape(self):
        """Test that path traversal attempts are blocked"""
        with tempfile.TemporaryDirectory() as tmpdir:
            with pytest.raises(StorageError, match="traversal"):
                safe_join_path(tmpdir, ['..', 'etc', 'passwd'])


class TestFileOperations:
    """Test file creation and I/O operations"""
    
    def test_preallocate_single_file(self):
        """Test preallocation of single file"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['test.txt'], length=1000)]
            layout = build_file_layout(files)
            
            preallocate_files(layout, tmpdir)
            
            file_path = Path(tmpdir) / 'test.txt'
            assert file_path.exists()
            assert file_path.stat().st_size == 1000
    
    def test_preallocate_multi_file_with_directories(self):
        """Test preallocation with nested directory structure"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [
                TorrentFileSpec(path_segments=['root', 'file1.txt'], length=500),
                TorrentFileSpec(path_segments=['root', 'sub', 'file2.txt'], length=1000)
            ]
            layout = build_file_layout(files)
            
            preallocate_files(layout, tmpdir)
            
            file1 = Path(tmpdir) / 'root' / 'file1.txt'
            file2 = Path(tmpdir) / 'root' / 'sub' / 'file2.txt'
            
            assert file1.exists()
            assert file1.stat().st_size == 500
            assert file2.exists()
            assert file2.stat().st_size == 1000
    
    def test_preallocate_zero_length_file(self):
        """Test preallocation of zero-length file"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['empty.txt'], length=0)]
            layout = build_file_layout(files)
            
            preallocate_files(layout, tmpdir)
            
            file_path = Path(tmpdir) / 'empty.txt'
            assert file_path.exists()
            assert file_path.stat().st_size == 0


class TestWriteRead:
    """Test write and read operations"""
    
    def test_write_read_single_file(self):
        """Test writing and reading from single file"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['data.bin'], length=1000)]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            # Write data at offset 100
            test_data = b'Hello, World!'
            write_at_global_offset(layout, tmpdir, 100, test_data)
            
            # Read it back
            read_data = read_at_global_offset(layout, tmpdir, 100, len(test_data))
            assert read_data == test_data
    
    def test_write_spanning_files(self):
        """Test writing data that spans multiple files"""
        with tempfile.TemporaryDirectory() as tmpdir:
            # Two files: 500 bytes each
            files = [
                TorrentFileSpec(path_segments=['file1.bin'], length=500),
                TorrentFileSpec(path_segments=['file2.bin'], length=500)
            ]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            # Write 100 bytes starting at offset 450 (spans both files)
            test_data = b'X' * 100
            write_at_global_offset(layout, tmpdir, 450, test_data)
            
            # Read back
            read_data = read_at_global_offset(layout, tmpdir, 450, 100)
            assert read_data == test_data
            
            # Verify it was split correctly:
            # First 50 bytes in file1 (offsets 450-499)
            # Next 50 bytes in file2 (offsets 500-549 = 0-49 in file2)
            file1_data = read_at_global_offset(layout, tmpdir, 450, 50)
            file2_data = read_at_global_offset(layout, tmpdir, 500, 50)
            
            assert file1_data == b'X' * 50
            assert file2_data == b'X' * 50
    
    def test_write_spanning_three_files(self):
        """Test writing data that spans three files"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [
                TorrentFileSpec(path_segments=['f1.bin'], length=100),
                TorrentFileSpec(path_segments=['f2.bin'], length=100),
                TorrentFileSpec(path_segments=['f3.bin'], length=100)
            ]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            # Write 150 bytes at offset 50 (spans all three files)
            test_data = bytes(range(150))  # Unique bytes to verify ordering
            write_at_global_offset(layout, tmpdir, 50, test_data)
            
            # Read back
            read_data = read_at_global_offset(layout, tmpdir, 50, 150)
            assert read_data == test_data
    
    def test_write_at_file_boundary(self):
        """Test writing exactly at file boundaries"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [
                TorrentFileSpec(path_segments=['f1.bin'], length=100),
                TorrentFileSpec(path_segments=['f2.bin'], length=100)
            ]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            # Write at exact boundary
            test_data = b'BOUNDARY'
            write_at_global_offset(layout, tmpdir, 100, test_data)
            
            read_data = read_at_global_offset(layout, tmpdir, 100, len(test_data))
            assert read_data == test_data
    
    def test_write_empty_data(self):
        """Test writing empty data (should be no-op)"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['test.bin'], length=100)]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            # Should not raise error
            write_at_global_offset(layout, tmpdir, 50, b'')
    
    def test_read_empty_data(self):
        """Test reading zero bytes"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['test.bin'], length=100)]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            data = read_at_global_offset(layout, tmpdir, 50, 0)
            assert data == b''


class TestTorrentStorage:
    """Test high-level TorrentStorage class"""
    
    def test_storage_initialization(self):
        """Test storage initialization"""
        files = [TorrentFileSpec(path_segments=['file.bin'], length=1000)]
        storage = TorrentStorage(files, '/tmp/test', piece_length=256)
        
        assert storage.piece_length == 256
        assert storage.total_length == 1000
        assert len(storage.layout) == 1
    
    def test_write_read_piece(self):
        """Test writing and reading complete pieces"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['data.bin'], length=1024)]
            storage = TorrentStorage(files, tmpdir, piece_length=256)
            storage.preallocate()
            
            # Write piece 0
            piece_data = b'A' * 256
            storage.write_piece(0, piece_data)
            
            # Read it back
            read_data = storage.read_piece(0)
            assert read_data == piece_data
    
    def test_write_block(self):
        """Test writing blocks within pieces"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [TorrentFileSpec(path_segments=['data.bin'], length=1024)]
            storage = TorrentStorage(files, tmpdir, piece_length=256)
            storage.preallocate()
            
            # Write blocks to piece 1
            storage.write_block(1, 0, b'AAAA')
            storage.write_block(1, 4, b'BBBB')
            storage.write_block(1, 8, b'CCCC')
            
            # Read the piece
            piece_data = storage.read_piece(1)
            assert piece_data[:12] == b'AAAABBBBCCCC'
    
    def test_last_piece_handling(self):
        """Test handling of last piece (which may be shorter)"""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 500 bytes total, 256 byte pieces
            # Piece 0: 256 bytes
            # Piece 1: 244 bytes (last piece)
            files = [TorrentFileSpec(path_segments=['small.bin'], length=500)]
            storage = TorrentStorage(files, tmpdir, piece_length=256)
            storage.preallocate()
            
            # Write last piece
            last_piece_data = b'Z' * 244
            storage.write_piece(1, last_piece_data)
            
            # Read with auto-calculated length
            read_data = storage.read_piece(1)
            assert len(read_data) == 244
            assert read_data == last_piece_data
    
    def test_multi_file_piece_spanning(self):
        """Test pieces spanning multiple files"""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 3 files of 200 bytes each, piece length 256
            files = [
                TorrentFileSpec(path_segments=['part1.bin'], length=200),
                TorrentFileSpec(path_segments=['part2.bin'], length=200),
                TorrentFileSpec(path_segments=['part3.bin'], length=200)
            ]
            storage = TorrentStorage(files, tmpdir, piece_length=256)
            storage.preallocate()
            
            # Piece 0: bytes 0-255 (spans file1 and file2)
            piece0_data = bytes(range(256))
            storage.write_piece(0, piece0_data)
            
            # Verify
            read_data = storage.read_piece(0)
            assert read_data == piece0_data
            
            # Piece 1: bytes 256-511 (spans file2 and file3)
            piece1_data = bytes((i % 256) for i in range(100, 356))  # Different pattern
            storage.write_piece(1, piece1_data)
            
            read_data = storage.read_piece(1)
            assert read_data == piece1_data


class TestEdgeCases:
    """Test edge cases and error conditions"""
    
    def test_nested_directory_creation(self):
        """Test creation of deeply nested directories"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [
                TorrentFileSpec(
                    path_segments=['root', 'level1', 'level2', 'level3', 'deep.txt'],
                    length=100
                )
            ]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            file_path = Path(tmpdir) / 'root' / 'level1' / 'level2' / 'level3' / 'deep.txt'
            assert file_path.exists()
    
    def test_multiple_files_same_directory(self):
        """Test multiple files in the same directory"""
        with tempfile.TemporaryDirectory() as tmpdir:
            files = [
                TorrentFileSpec(path_segments=['dir', 'file1.txt'], length=100),
                TorrentFileSpec(path_segments=['dir', 'file2.txt'], length=200),
                TorrentFileSpec(path_segments=['dir', 'file3.txt'], length=300)
            ]
            layout = build_file_layout(files)
            preallocate_files(layout, tmpdir)
            
            dir_path = Path(tmpdir) / 'dir'
            assert dir_path.is_dir()
            assert (dir_path / 'file1.txt').exists()
            assert (dir_path / 'file2.txt').exists()
            assert (dir_path / 'file3.txt').exists()
