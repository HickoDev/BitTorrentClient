"""Tests for piece and block management"""

import pytest
import hashlib
from unittest.mock import Mock, MagicMock

from bt.pieces import (
    Block,
    Piece,
    PieceManager,
    PieceState,
    PieceError,
    VerificationError,
)
from bt.metainfo import TorrentMeta, TorrentFileSpec
from bt.wire import BLOCK_SIZE


class TestBlock:
    """Test Block class"""
    
    def test_block_creation(self):
        """Test creating a block"""
        block = Block(piece_index=0, begin=0, length=16384)
        
        assert block.piece_index == 0
        assert block.begin == 0
        assert block.length == 16384
        assert block.data is None
        assert not block.is_complete
    
    def test_block_with_data(self):
        """Test block with data"""
        data = b'X' * 1000
        block = Block(piece_index=5, begin=16384, length=1000, data=data)
        
        assert block.is_complete
        assert block.data == data


class TestPiece:
    """Test Piece class"""
    
    def test_piece_creation_single_block(self):
        """Test creating a piece with single block"""
        piece = Piece(index=0, length=16384, hash=b'X' * 20)
        
        assert piece.index == 0
        assert piece.length == 16384
        assert piece.state == PieceState.MISSING
        assert len(piece.blocks) == 1
        assert piece.blocks[0].length == 16384
    
    def test_piece_creation_multiple_blocks(self):
        """Test creating a piece with multiple blocks"""
        # 256 KiB piece = 16 blocks of 16 KiB
        piece = Piece(index=1, length=262144, hash=b'Y' * 20)
        
        assert len(piece.blocks) == 16
        for i, block in enumerate(piece.blocks):
            assert block.begin == i * BLOCK_SIZE
            assert block.length == BLOCK_SIZE
    
    def test_piece_creation_partial_last_block(self):
        """Test piece where last block is smaller"""
        # 100 KiB = 6 full blocks + 1 partial (4096 bytes)
        length = 102400
        piece = Piece(index=2, length=length, hash=b'Z' * 20)
        
        assert len(piece.blocks) == 7
        
        # First 6 blocks should be full size
        for i in range(6):
            assert piece.blocks[i].length == BLOCK_SIZE
        
        # Last block should be 4096 bytes
        assert piece.blocks[6].length == 4096
    
    def test_add_block_data(self):
        """Test adding block data"""
        piece = Piece(index=0, length=32768, hash=b'A' * 20)  # 2 blocks
        
        data1 = b'X' * 16384
        piece.add_block_data(0, data1)
        
        assert piece.blocks[0].data == data1
        assert piece.blocks[1].data is None
    
    def test_add_block_data_wrong_size(self):
        """Test error when block data size is wrong"""
        piece = Piece(index=0, length=16384, hash=b'B' * 20)
        
        with pytest.raises(PieceError, match="length .* doesn't match"):
            piece.add_block_data(0, b'X' * 1000)
    
    def test_add_block_data_invalid_offset(self):
        """Test error when block offset is invalid"""
        piece = Piece(index=0, length=16384, hash=b'C' * 20)
        
        with pytest.raises(PieceError, match="No block found"):
            piece.add_block_data(99999, b'X' * 16384)
    
    def test_is_complete(self):
        """Test checking if piece is complete"""
        piece = Piece(index=0, length=32768, hash=b'D' * 20)  # 2 blocks
        
        assert not piece.is_complete()
        
        piece.add_block_data(0, b'X' * 16384)
        assert not piece.is_complete()
        
        piece.add_block_data(16384, b'Y' * 16384)
        assert piece.is_complete()
    
    def test_get_data(self):
        """Test assembling piece data from blocks"""
        piece = Piece(index=0, length=32768, hash=b'E' * 20)
        
        data1 = b'A' * 16384
        data2 = b'B' * 16384
        
        piece.add_block_data(0, data1)
        piece.add_block_data(16384, data2)
        
        full_data = piece.get_data()
        assert full_data == data1 + data2
        assert len(full_data) == 32768
    
    def test_get_data_incomplete(self):
        """Test error getting data from incomplete piece"""
        piece = Piece(index=0, length=32768, hash=b'F' * 20)
        
        piece.add_block_data(0, b'X' * 16384)
        
        with pytest.raises(PieceError, match="is not complete"):
            piece.get_data()
    
    def test_verify_hash_success(self):
        """Test successful hash verification"""
        data = b'Test piece data for verification'
        expected_hash = hashlib.sha1(data).digest()
        
        piece = Piece(index=0, length=len(data), hash=expected_hash)
        piece.add_block_data(0, data)
        
        assert piece.verify_hash()
    
    def test_verify_hash_failure(self):
        """Test failed hash verification"""
        data = b'Test piece data'
        wrong_hash = b'W' * 20
        
        piece = Piece(index=0, length=len(data), hash=wrong_hash)
        piece.add_block_data(0, data)
        
        assert not piece.verify_hash()
    
    def test_get_missing_blocks(self):
        """Test getting missing blocks"""
        piece = Piece(index=0, length=49152, hash=b'G' * 20)  # 3 blocks
        
        missing = piece.get_missing_blocks()
        assert len(missing) == 3
        
        piece.add_block_data(0, b'X' * 16384)
        missing = piece.get_missing_blocks()
        assert len(missing) == 2
        
        piece.add_block_data(16384, b'Y' * 16384)
        piece.add_block_data(32768, b'Z' * 16384)
        missing = piece.get_missing_blocks()
        assert len(missing) == 0
    
    def test_reset(self):
        """Test resetting piece"""
        piece = Piece(index=0, length=16384, hash=b'H' * 20)
        
        piece.add_block_data(0, b'X' * 16384)
        piece.state = PieceState.COMPLETE
        
        piece.reset()
        
        assert piece.state == PieceState.MISSING
        assert piece.blocks[0].data is None


class TestPieceManager:
    """Test PieceManager class"""
    
    def create_test_meta(self, num_pieces=10, piece_length=262144):
        """Create test torrent metadata"""
        # Generate fake hashes
        piece_hashes = [hashlib.sha1(str(i).encode()).digest() for i in range(num_pieces)]
        
        return TorrentMeta(
            name='test.file',
            piece_length=piece_length,
            piece_hashes=piece_hashes,
            files=[TorrentFileSpec(['test.file'], piece_length * num_pieces)],
            total_length=piece_length * num_pieces,
            infohash=b'T' * 20,
            announce='http://tracker.test',
            announce_list=[]
        )
    
    def test_piece_manager_creation(self):
        """Test creating piece manager"""
        meta = self.create_test_meta(num_pieces=5)
        storage = Mock()
        
        manager = PieceManager(meta, storage)
        
        assert len(manager.pieces) == 5
        assert len(manager.have_pieces) == 0
        assert len(manager.pending_requests) == 0
    
    def test_piece_manager_last_piece_smaller(self):
        """Test that last piece can be smaller"""
        # 10 pieces of 256 KiB, but total is 2.4 MB (last piece is smaller)
        piece_length = 262144
        total_length = 2516582  # Not evenly divisible
        num_pieces = 10
        
        piece_hashes = [hashlib.sha1(str(i).encode()).digest() for i in range(num_pieces)]
        
        meta = TorrentMeta(
            name='test.file',
            piece_length=piece_length,
            piece_hashes=piece_hashes,
            files=[TorrentFileSpec(['test.file'], total_length)],
            total_length=total_length,
            infohash=b'T' * 20,
            announce='http://tracker.test',
            announce_list=[]
        )
        
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        # First 9 pieces should be full size
        for i in range(9):
            assert manager.pieces[i].length == piece_length
        
        # Last piece should be smaller
        expected_last = total_length - (9 * piece_length)
        assert manager.pieces[9].length == expected_last
    
    def test_get_piece(self):
        """Test getting piece by index"""
        meta = self.create_test_meta(num_pieces=3)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        piece = manager.get_piece(1)
        assert piece.index == 1
    
    def test_get_piece_invalid_index(self):
        """Test error with invalid piece index"""
        meta = self.create_test_meta(num_pieces=3)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        with pytest.raises(PieceError, match="Invalid piece index"):
            manager.get_piece(10)
    
    def test_have_piece(self):
        """Test checking if we have a piece"""
        meta = self.create_test_meta(num_pieces=3)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        assert not manager.have_piece(0)
        
        manager.have_pieces.add(0)
        assert manager.have_piece(0)
    
    def test_get_next_request(self):
        """Test getting next block to request"""
        meta = self.create_test_meta(num_pieces=3, piece_length=32768)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        peer_has = {0, 1, 2}
        
        request = manager.get_next_request(peer_has)
        assert request is not None
        
        piece_idx, begin, length = request
        assert piece_idx == 0
        assert begin == 0
        assert length == 16384
    
    def test_get_next_request_skip_have(self):
        """Test that we don't request pieces we already have"""
        meta = self.create_test_meta(num_pieces=3, piece_length=32768)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        manager.have_pieces.add(0)
        peer_has = {0, 1, 2}
        
        request = manager.get_next_request(peer_has)
        piece_idx, begin, length = request
        
        # Should skip piece 0 and request from piece 1
        assert piece_idx == 1
    
    def test_get_next_request_peer_doesnt_have(self):
        """Test when peer doesn't have any pieces we need"""
        meta = self.create_test_meta(num_pieces=3)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        peer_has = set()  # Peer has nothing
        
        request = manager.get_next_request(peer_has)
        assert request is None
    
    def test_get_next_request_no_duplicates(self):
        """Test that we don't request same block twice"""
        meta = self.create_test_meta(num_pieces=3, piece_length=32768)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        peer_has = {0}
        
        # First request
        request1 = manager.get_next_request(peer_has)
        assert request1 == (0, 0, 16384)
        
        # Second request should be next block
        request2 = manager.get_next_request(peer_has)
        assert request2 == (0, 16384, 16384)
        
        # Should not request same block again
        assert request1 != request2
    
    def test_add_block(self):
        """Test adding block data"""
        # Small piece for testing
        data = b'X' * 16384
        expected_hash = hashlib.sha1(data).digest()
        
        meta = TorrentMeta(
            name='test.file',
            piece_length=16384,
            piece_hashes=[expected_hash],
            files=[TorrentFileSpec(['test.file'], 16384)],
            total_length=16384,
            infohash=b'T' * 20,
            announce='http://tracker.test',
            announce_list=[]
        )
        
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        # Add block
        result = manager.add_block(0, 0, data)
        
        # Should return piece index when complete and verified
        assert result == 0
        assert manager.have_piece(0)
        
        # Should have written to storage
        storage.write_at_global_offset.assert_called_once_with(0, data)
    
    def test_add_block_hash_failure(self):
        """Test that bad hash causes piece reset"""
        wrong_hash = b'W' * 20
        
        meta = TorrentMeta(
            name='test.file',
            piece_length=16384,
            piece_hashes=[wrong_hash],
            files=[TorrentFileSpec(['test.file'], 16384)],
            total_length=16384,
            infohash=b'T' * 20,
            announce='http://tracker.test',
            announce_list=[]
        )
        
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        # Add block with wrong hash
        result = manager.add_block(0, 0, b'X' * 16384)
        
        # Should return None (verification failed)
        assert result is None
        assert not manager.have_piece(0)
        
        # Piece should be reset to MISSING (after failed verification)
        piece = manager.get_piece(0)
        assert piece.state == PieceState.MISSING
        assert piece.blocks[0].data is None  # Block data should be cleared
    
    def test_add_block_multiple_blocks(self):
        """Test adding multiple blocks to complete piece"""
        data1 = b'A' * 16384
        data2 = b'B' * 16384
        full_data = data1 + data2
        expected_hash = hashlib.sha1(full_data).digest()
        
        meta = TorrentMeta(
            name='test.file',
            piece_length=32768,
            piece_hashes=[expected_hash],
            files=[TorrentFileSpec(['test.file'], 32768)],
            total_length=32768,
            infohash=b'T' * 20,
            announce='http://tracker.test',
            announce_list=[]
        )
        
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        # Add first block
        result1 = manager.add_block(0, 0, data1)
        assert result1 is None  # Not complete yet
        
        # Add second block
        result2 = manager.add_block(0, 16384, data2)
        assert result2 == 0  # Complete and verified
        
        # Should have written full data
        storage.write_at_global_offset.assert_called_once_with(0, full_data)
    
    def test_create_bitfield(self):
        """Test creating bitfield"""
        meta = self.create_test_meta(num_pieces=10)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        # No pieces yet
        bitfield = manager.create_bitfield()
        assert bitfield == b'\x00\x00'
        
        # Add some pieces
        manager.have_pieces.add(0)  # First bit
        manager.have_pieces.add(7)  # Eighth bit
        manager.have_pieces.add(8)  # Ninth bit
        
        bitfield = manager.create_bitfield()
        # Byte 0: 10000001 = 0x81
        # Byte 1: 10000000 = 0x80
        assert bitfield == b'\x81\x80'
    
    def test_parse_peer_bitfield(self):
        """Test parsing peer bitfield"""
        # Byte 0: 11000000 = 0xC0 (pieces 0, 1)
        # Byte 1: 10100000 = 0xA0 (pieces 8, 10)
        bitfield = b'\xc0\xa0'
        
        peer_has = PieceManager.parse_peer_bitfield(bitfield, num_pieces=16)
        
        assert peer_has == {0, 1, 8, 10}
    
    def test_get_completion_percentage(self):
        """Test completion percentage calculation"""
        meta = self.create_test_meta(num_pieces=10)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        assert manager.get_completion_percentage() == 0.0
        
        manager.have_pieces.add(0)
        assert manager.get_completion_percentage() == 10.0
        
        for i in range(10):
            manager.have_pieces.add(i)
        assert manager.get_completion_percentage() == 100.0
    
    def test_is_complete(self):
        """Test checking if download is complete"""
        meta = self.create_test_meta(num_pieces=3)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        assert not manager.is_complete()
        
        manager.have_pieces.add(0)
        manager.have_pieces.add(1)
        assert not manager.is_complete()
        
        manager.have_pieces.add(2)
        assert manager.is_complete()
    
    def test_get_stats(self):
        """Test getting download statistics"""
        meta = self.create_test_meta(num_pieces=5)
        storage = Mock()
        manager = PieceManager(meta, storage)
        
        stats = manager.get_stats()
        assert stats['total_pieces'] == 5
        assert stats['missing'] == 5
        assert stats['complete'] == 0
        
        # Simulate some progress
        manager.have_pieces.add(0)
        manager.pieces[0].state = PieceState.COMPLETE
        manager.pieces[1].state = PieceState.PENDING
        manager.pending_requests.add((1, 0))
        
        stats = manager.get_stats()
        assert stats['complete'] == 1
        assert stats['pending'] == 1
        assert stats['missing'] == 3
        assert stats['pending_requests'] == 1
