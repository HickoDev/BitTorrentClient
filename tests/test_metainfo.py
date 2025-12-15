"""Tests for metainfo module"""

import hashlib
import pytest
from bt.metainfo import (
    parse_torrent_data,
    TorrentMeta,
    TorrentFileSpec,
    MetainfoError,
    format_infohash,
    format_size
)
from bt.bencode import bencode


class TestMetainfoSingleFile:
    """Test parsing single-file torrents"""
    
    def test_minimal_single_file(self):
        """Test parsing a minimal single-file torrent"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'pieces': b'A' * 20,  # One piece
            b'length': 1024
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com:6969/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.name == 'test.txt'
        assert meta.piece_length == 16384
        assert len(meta.piece_hashes) == 1
        assert meta.piece_hashes[0] == b'A' * 20
        assert meta.total_length == 1024
        assert len(meta.files) == 1
        assert meta.files[0].path_segments == ['test.txt']
        assert meta.files[0].length == 1024
        assert meta.announce == 'http://tracker.example.com:6969/announce'
        assert len(meta.infohash) == 20
    
    def test_infohash_computation(self):
        """Test that infohash is computed correctly"""
        info_dict = {
            b'name': b'file.bin',
            b'piece length': 32768,
            b'pieces': b'X' * 40,  # Two pieces
            b'length': 50000
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.test.com/announce',
            b'info': info_dict
        }
        
        # Compute expected infohash
        expected_infohash = hashlib.sha1(bencode(info_dict)).digest()
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.infohash == expected_infohash
        assert len(meta.infohash) == 20
    
    def test_multiple_pieces(self):
        """Test parsing torrent with multiple pieces"""
        num_pieces = 5
        info_dict = {
            b'name': b'big_file.iso',
            b'piece length': 262144,
            b'pieces': b'H' * (20 * num_pieces),
            b'length': 1000000
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert len(meta.piece_hashes) == num_pieces
        for piece_hash in meta.piece_hashes:
            assert len(piece_hash) == 20
            assert piece_hash == b'H' * 20


class TestMetainfoMultiFile:
    """Test parsing multi-file torrents"""
    
    def test_multi_file_torrent(self):
        """Test parsing a multi-file torrent"""
        info_dict = {
            b'name': b'project',
            b'piece length': 16384,
            b'pieces': b'P' * 20,
            b'files': [
                {
                    b'length': 500,
                    b'path': [b'readme.txt']
                },
                {
                    b'length': 1500,
                    b'path': [b'src', b'main.py']
                },
                {
                    b'length': 2000,
                    b'path': [b'src', b'utils.py']
                }
            ]
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.test.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.name == 'project'
        assert meta.total_length == 4000
        assert len(meta.files) == 3
        
        # Check file paths
        assert meta.files[0].path_segments == ['project', 'readme.txt']
        assert meta.files[0].length == 500
        
        assert meta.files[1].path_segments == ['project', 'src', 'main.py']
        assert meta.files[1].length == 1500
        
        assert meta.files[2].path_segments == ['project', 'src', 'utils.py']
        assert meta.files[2].length == 2000
    
    def test_nested_directories(self):
        """Test multi-file with deeply nested paths"""
        info_dict = {
            b'name': b'root',
            b'piece length': 16384,
            b'pieces': b'D' * 20,
            b'files': [
                {
                    b'length': 100,
                    b'path': [b'a', b'b', b'c', b'deep.txt']
                }
            ]
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.files[0].path_segments == ['root', 'a', 'b', 'c', 'deep.txt']


class TestAnnounceList:
    """Test announce-list parsing"""
    
    def test_announce_list(self):
        """Test parsing announce-list with multiple tiers"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'pieces': b'T' * 20,
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://primary.tracker.com/announce',
            b'announce-list': [
                [b'http://tracker1.com/announce', b'http://tracker2.com/announce'],
                [b'http://backup.tracker.com/announce']
            ],
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.announce == 'http://primary.tracker.com/announce'
        assert len(meta.announce_list) == 2
        assert meta.announce_list[0] == ['http://tracker1.com/announce', 'http://tracker2.com/announce']
        assert meta.announce_list[1] == ['http://backup.tracker.com/announce']
    
    def test_no_announce(self):
        """Test torrent without announce URL"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'pieces': b'N' * 20,
            b'length': 100
        }
        
        torrent_dict = {
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        assert meta.announce is None
        assert meta.announce_list == []


class TestMetainfoValidation:
    """Test validation and error handling"""
    
    def test_missing_info_dict(self):
        """Test error when info dict is missing"""
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce'
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="Missing 'info'"):
            parse_torrent_data(raw_data)
    
    def test_missing_name(self):
        """Test error when name is missing"""
        info_dict = {
            b'piece length': 16384,
            b'pieces': b'X' * 20,
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="Missing 'name'"):
            parse_torrent_data(raw_data)
    
    def test_missing_piece_length(self):
        """Test error when piece length is missing"""
        info_dict = {
            b'name': b'test.txt',
            b'pieces': b'X' * 20,
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="Missing 'piece length'"):
            parse_torrent_data(raw_data)
    
    def test_missing_pieces(self):
        """Test error when pieces are missing"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="Missing 'pieces'"):
            parse_torrent_data(raw_data)
    
    def test_invalid_pieces_length(self):
        """Test error when pieces length is not multiple of 20"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'pieces': b'X' * 19,  # Not multiple of 20
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="multiple of 20"):
            parse_torrent_data(raw_data)
    
    def test_single_file_missing_length(self):
        """Test error for single-file torrent without length"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': 16384,
            b'pieces': b'X' * 20
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="missing 'length'"):
            parse_torrent_data(raw_data)
    
    def test_negative_piece_length(self):
        """Test error for negative piece length"""
        info_dict = {
            b'name': b'test.txt',
            b'piece length': -1,
            b'pieces': b'X' * 20,
            b'length': 100
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="must be positive"):
            parse_torrent_data(raw_data)
    
    def test_empty_files_list(self):
        """Test error for empty files list in multi-file mode"""
        info_dict = {
            b'name': b'test',
            b'piece length': 16384,
            b'pieces': b'X' * 20,
            b'files': []
        }
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        raw_data = bencode(torrent_dict)
        
        with pytest.raises(MetainfoError, match="cannot be empty"):
            parse_torrent_data(raw_data)


class TestUtilityFunctions:
    """Test utility functions"""
    
    def test_format_infohash(self):
        """Test infohash hex formatting"""
        infohash = b'\x12\x34\x56\x78\x9a\xbc\xde\xf0' * 2 + b'\x12\x34\x56\x78'
        hex_str = format_infohash(infohash)
        assert hex_str == '123456789abcdef0123456789abcdef012345678'
        assert len(hex_str) == 40
    
    def test_format_size(self):
        """Test human-readable size formatting"""
        assert format_size(500) == '500.00 B'
        assert format_size(1024) == '1.00 KB'
        assert format_size(1024 * 1024) == '1.00 MB'
        assert format_size(1024 * 1024 * 1024) == '1.00 GB'
        assert format_size(1536) == '1.50 KB'


class TestRoundtrip:
    """Test that parsing and re-encoding produces consistent infohash"""
    
    def test_infohash_stability(self):
        """Test that infohash remains stable after parse"""
        info_dict = {
            b'name': b'stable.txt',
            b'piece length': 16384,
            b'pieces': b'S' * 60,  # 3 pieces
            b'length': 40000
        }
        
        # Create torrent and compute original infohash
        original_infohash = hashlib.sha1(bencode(info_dict)).digest()
        
        torrent_dict = {
            b'announce': b'http://tracker.example.com/announce',
            b'info': info_dict
        }
        
        # Parse it
        raw_data = bencode(torrent_dict)
        meta = parse_torrent_data(raw_data)
        
        # Infohash should match
        assert meta.infohash == original_infohash
