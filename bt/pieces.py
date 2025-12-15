"""Piece and block management for BitTorrent downloads.

Handles piece state tracking, block requests, assembly, and verification.
"""

import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple
from enum import Enum

from bt.metainfo import TorrentMeta
from bt.storage import TorrentStorage
from bt.wire import BLOCK_SIZE


class PieceState(Enum):
    """State of a piece in the download pipeline."""
    MISSING = "missing"      # Don't have it yet
    PENDING = "pending"      # Requested blocks, waiting for data
    COMPLETE = "complete"    # Have all blocks, verified hash
    FAILED = "failed"        # Hash verification failed


class PieceError(Exception):
    """Base exception for piece management errors."""
    pass


class VerificationError(PieceError):
    """Piece hash verification failed."""
    pass


@dataclass
class Block:
    """Represents a block within a piece."""
    piece_index: int
    begin: int          # Offset within piece
    length: int         # Block size (typically 16 KiB)
    data: Optional[bytes] = None
    
    @property
    def is_complete(self) -> bool:
        """Check if block has data."""
        return self.data is not None


@dataclass
class Piece:
    """Represents a piece with its blocks."""
    index: int
    length: int
    hash: bytes  # Expected SHA-1 hash (20 bytes)
    state: PieceState = PieceState.MISSING
    blocks: List[Block] = field(default_factory=list)
    
    def __post_init__(self):
        """Initialize blocks if not provided."""
        if not self.blocks:
            self._create_blocks()
    
    def _create_blocks(self):
        """Divide piece into blocks."""
        num_blocks = (self.length + BLOCK_SIZE - 1) // BLOCK_SIZE
        
        for i in range(num_blocks):
            begin = i * BLOCK_SIZE
            # Last block might be smaller
            length = min(BLOCK_SIZE, self.length - begin)
            
            self.blocks.append(Block(
                piece_index=self.index,
                begin=begin,
                length=length
            ))
    
    def add_block_data(self, begin: int, data: bytes) -> None:
        """Add data for a block.
        
        Args:
            begin: Offset within piece
            data: Block data
            
        Raises:
            PieceError: If block not found or data size mismatch
        """
        # Find the block
        for block in self.blocks:
            if block.begin == begin:
                if len(data) != block.length:
                    raise PieceError(
                        f"Block data length {len(data)} doesn't match "
                        f"expected {block.length}"
                    )
                block.data = data
                return
        
        raise PieceError(f"No block found at offset {begin} in piece {self.index}")
    
    def is_complete(self) -> bool:
        """Check if all blocks have data."""
        return all(block.is_complete for block in self.blocks)
    
    def get_data(self) -> bytes:
        """Assemble all blocks into complete piece data.
        
        Returns:
            Complete piece data
            
        Raises:
            PieceError: If piece is not complete
        """
        if not self.is_complete():
            raise PieceError(f"Piece {self.index} is not complete")
        
        return b''.join(block.data for block in self.blocks)
    
    def verify_hash(self) -> bool:
        """Verify piece hash matches expected hash.
        
        Returns:
            True if hash matches, False otherwise
            
        Raises:
            PieceError: If piece is not complete
        """
        data = self.get_data()
        computed_hash = hashlib.sha1(data).digest()
        return computed_hash == self.hash
    
    def get_missing_blocks(self) -> List[Block]:
        """Get list of blocks that still need data.
        
        Returns:
            List of incomplete blocks
        """
        return [block for block in self.blocks if not block.is_complete]
    
    def reset(self):
        """Reset piece to initial state (clear all block data)."""
        self.state = PieceState.MISSING
        for block in self.blocks:
            block.data = None


class PieceManager:
    """Manages piece downloading, assembly, and verification.
    
    Tracks piece states, coordinates block requests, verifies hashes,
    and writes verified pieces to storage.
    """
    
    def __init__(self, meta: TorrentMeta, storage: TorrentStorage):
        """Initialize piece manager.
        
        Args:
            meta: Torrent metadata
            storage: Storage manager for writing pieces
        """
        self.meta = meta
        self.storage = storage
        
        # Create pieces from metadata
        self.pieces: List[Piece] = []
        self._create_pieces()
        
        # Track which pieces we have
        self.have_pieces: Set[int] = set()
        
        # Track pending block requests (to avoid duplicate requests)
        self.pending_requests: Set[Tuple[int, int]] = set()  # (piece_index, begin)
    
    def _create_pieces(self):
        """Create piece objects from torrent metadata."""
        num_pieces = len(self.meta.piece_hashes)
        piece_length = self.meta.piece_length
        
        for i in range(num_pieces):
            # Last piece might be smaller
            if i == num_pieces - 1:
                length = self.meta.total_length - (i * piece_length)
            else:
                length = piece_length
            
            piece = Piece(
                index=i,
                length=length,
                hash=self.meta.piece_hashes[i]
            )
            self.pieces.append(piece)
    
    def get_piece(self, piece_index: int) -> Piece:
        """Get piece by index.
        
        Args:
            piece_index: Piece index
            
        Returns:
            Piece object
            
        Raises:
            PieceError: If piece index is invalid
        """
        if piece_index < 0 or piece_index >= len(self.pieces):
            raise PieceError(f"Invalid piece index: {piece_index}")
        
        return self.pieces[piece_index]
    
    def have_piece(self, piece_index: int) -> bool:
        """Check if we have a piece.
        
        Args:
            piece_index: Piece index
            
        Returns:
            True if we have the piece
        """
        return piece_index in self.have_pieces
    
    def get_next_request(self, peer_has_pieces: Set[int]) -> Optional[Tuple[int, int, int]]:
        """Get next block to request from peer.
        
        Args:
            peer_has_pieces: Set of piece indices the peer has
            
        Returns:
            Tuple of (piece_index, begin, length) or None if nothing to request
        """
        # Find a piece we need that the peer has
        for piece in self.pieces:
            if piece.index in self.have_pieces:
                continue  # We already have this piece
            
            if piece.index not in peer_has_pieces:
                continue  # Peer doesn't have this piece
            
            # Get missing blocks
            missing_blocks = piece.get_missing_blocks()
            
            for block in missing_blocks:
                request_key = (block.piece_index, block.begin)
                if request_key not in self.pending_requests:
                    # Mark as pending and return
                    self.pending_requests.add(request_key)
                    piece.state = PieceState.PENDING
                    return (block.piece_index, block.begin, block.length)
        
        return None
    
    def add_block(self, piece_index: int, begin: int, data: bytes) -> Optional[int]:
        """Add received block data to piece.
        
        Args:
            piece_index: Piece index
            begin: Offset within piece
            data: Block data
            
        Returns:
            Piece index if piece is now complete and verified, None otherwise
            
        Raises:
            PieceError: If block is invalid
        """
        piece = self.get_piece(piece_index)
        
        # Remove from pending requests
        request_key = (piece_index, begin)
        self.pending_requests.discard(request_key)
        
        # Add block data
        piece.add_block_data(begin, data)
        
        # Check if piece is complete
        if piece.is_complete():
            return self._handle_complete_piece(piece)
        
        return None
    
    def _handle_complete_piece(self, piece: Piece) -> Optional[int]:
        """Handle a complete piece (verify and write).
        
        Args:
            piece: Complete piece
            
        Returns:
            Piece index if successful, None if verification failed
        """
        # Verify hash
        if not piece.verify_hash():
            # Hash verification failed
            piece.state = PieceState.FAILED
            piece.reset()
            # Clear pending requests for this piece
            for block in piece.blocks:
                self.pending_requests.discard((piece.index, block.begin))
            return None
        
        # Hash verified! Write to storage
        try:
            piece_data = piece.get_data()
            global_offset = piece.index * self.meta.piece_length
            self.storage.write_at_global_offset(global_offset, piece_data)
            
            # Mark as complete
            piece.state = PieceState.COMPLETE
            self.have_pieces.add(piece.index)
            
            return piece.index
            
        except Exception as e:
            # Storage error
            piece.state = PieceState.FAILED
            piece.reset()
            raise PieceError(f"Failed to write piece {piece.index}: {e}")
    
    def create_bitfield(self) -> bytes:
        """Create bitfield representing which pieces we have.
        
        Returns:
            Bitfield bytes (each bit represents a piece)
        """
        num_pieces = len(self.pieces)
        num_bytes = (num_pieces + 7) // 8
        
        bitfield = bytearray(num_bytes)
        
        for piece_index in self.have_pieces:
            byte_index = piece_index // 8
            bit_index = 7 - (piece_index % 8)  # MSB first
            bitfield[byte_index] |= (1 << bit_index)
        
        return bytes(bitfield)
    
    @staticmethod
    def parse_peer_bitfield(bitfield: bytes, num_pieces: int) -> Set[int]:
        """Parse peer bitfield to get set of piece indices.
        
        Args:
            bitfield: Bitfield bytes
            num_pieces: Total number of pieces in torrent
            
        Returns:
            Set of piece indices the peer has
        """
        peer_has = set()
        
        for piece_index in range(num_pieces):
            byte_index = piece_index // 8
            bit_index = 7 - (piece_index % 8)  # MSB first
            
            if byte_index < len(bitfield):
                if bitfield[byte_index] & (1 << bit_index):
                    peer_has.add(piece_index)
        
        return peer_has
    
    def get_completion_percentage(self) -> float:
        """Get download completion percentage.
        
        Returns:
            Percentage (0-100) of pieces downloaded
        """
        if not self.pieces:
            return 0.0
        
        return (len(self.have_pieces) / len(self.pieces)) * 100.0
    
    def is_complete(self) -> bool:
        """Check if download is complete.
        
        Returns:
            True if all pieces are downloaded and verified
        """
        return len(self.have_pieces) == len(self.pieces)
    
    def get_stats(self) -> Dict[str, int]:
        """Get download statistics.
        
        Returns:
            Dictionary with download stats
        """
        missing = sum(1 for p in self.pieces if p.state == PieceState.MISSING)
        pending = sum(1 for p in self.pieces if p.state == PieceState.PENDING)
        complete = len(self.have_pieces)
        failed = sum(1 for p in self.pieces if p.state == PieceState.FAILED)
        
        return {
            'total_pieces': len(self.pieces),
            'missing': missing,
            'pending': pending,
            'complete': complete,
            'failed': failed,
            'pending_requests': len(self.pending_requests)
        }
