"""BitTorrent peer wire protocol implementation.

Implements the peer-to-peer TCP protocol for exchanging pieces.
Includes handshake, message framing, and all standard message types.

Reference: http://www.bittorrent.org/beps/bep_0003.html
"""

import socket
import struct
from dataclasses import dataclass
from typing import Optional, Tuple
from enum import IntEnum


class MessageType(IntEnum):
    """Message type IDs for peer wire protocol."""
    CHOKE = 0
    UNCHOKE = 1
    INTERESTED = 2
    NOT_INTERESTED = 3
    HAVE = 4
    BITFIELD = 5
    REQUEST = 6
    PIECE = 7
    CANCEL = 8


class WireError(Exception):
    """Base exception for wire protocol errors."""
    pass


class HandshakeError(WireError):
    """Handshake validation failed."""
    pass


class ConnectionError(WireError):
    """Connection-related error."""
    pass


class MessageError(WireError):
    """Message parsing/validation error."""
    pass


# Protocol constants
PROTOCOL_STRING = b'BitTorrent protocol'
PROTOCOL_STRING_LENGTH = 19
HANDSHAKE_LENGTH = 68  # 1 + 19 + 8 + 20 + 20
BLOCK_SIZE = 16384  # Standard block size (16 KiB)


@dataclass
class Handshake:
    """Represents a BitTorrent handshake message."""
    infohash: bytes  # 20 bytes
    peer_id: bytes   # 20 bytes
    reserved: bytes = b'\x00' * 8  # 8 bytes, extension flags
    
    def __post_init__(self):
        if len(self.infohash) != 20:
            raise ValueError(f"infohash must be 20 bytes, got {len(self.infohash)}")
        if len(self.peer_id) != 20:
            raise ValueError(f"peer_id must be 20 bytes, got {len(self.peer_id)}")
        if len(self.reserved) != 8:
            raise ValueError(f"reserved must be 8 bytes, got {len(self.reserved)}")
    
    def encode(self) -> bytes:
        """Encode handshake to bytes (68 bytes total)."""
        return (
            struct.pack('B', PROTOCOL_STRING_LENGTH) +
            PROTOCOL_STRING +
            self.reserved +
            self.infohash +
            self.peer_id
        )
    
    @classmethod
    def decode(cls, data: bytes) -> 'Handshake':
        """Decode handshake from bytes.
        
        Args:
            data: 68 bytes of handshake data
            
        Returns:
            Handshake object
            
        Raises:
            HandshakeError: If handshake is invalid
        """
        if len(data) != HANDSHAKE_LENGTH:
            raise HandshakeError(
                f"Handshake must be {HANDSHAKE_LENGTH} bytes, got {len(data)}"
            )
        
        # Parse components
        pstrlen = data[0]
        if pstrlen != PROTOCOL_STRING_LENGTH:
            raise HandshakeError(
                f"Protocol string length must be {PROTOCOL_STRING_LENGTH}, got {pstrlen}"
            )
        
        pstr = data[1:20]
        if pstr != PROTOCOL_STRING:
            raise HandshakeError(
                f"Invalid protocol string: {pstr!r}, expected {PROTOCOL_STRING!r}"
            )
        
        reserved = data[20:28]
        infohash = data[28:48]
        peer_id = data[48:68]
        
        return cls(infohash=infohash, peer_id=peer_id, reserved=reserved)


@dataclass
class Message:
    """Represents a peer wire protocol message."""
    message_id: Optional[int]  # None for keep-alive
    payload: bytes = b''
    
    def encode(self) -> bytes:
        """Encode message to bytes.
        
        Format: <length:4><message_id:1><payload>
        Keep-alive: <length:4> where length=0
        """
        if self.message_id is None:
            # Keep-alive: length = 0
            return struct.pack('!I', 0)
        
        # Regular message
        length = 1 + len(self.payload)
        return struct.pack('!IB', length, self.message_id) + self.payload
    
    @classmethod
    def decode(cls, length: int, data: bytes) -> 'Message':
        """Decode message from length prefix and data.
        
        Args:
            length: Message length (from 4-byte prefix)
            data: Message data (message_id + payload)
            
        Returns:
            Message object
            
        Raises:
            MessageError: If message is invalid
        """
        if length == 0:
            # Keep-alive
            return cls(message_id=None, payload=b'')
        
        if len(data) != length:
            raise MessageError(
                f"Message data length {len(data)} doesn't match prefix {length}"
            )
        
        message_id = data[0]
        payload = data[1:] if length > 1 else b''
        
        return cls(message_id=message_id, payload=payload)


class PeerConnection:
    """Manages a TCP connection to a peer.
    
    Handles handshake, message framing, and basic protocol state.
    """
    
    def __init__(self, host: str, port: int, timeout: float = 10.0):
        """Initialize peer connection.
        
        Args:
            host: Peer IP address
            port: Peer port number
            timeout: Socket timeout in seconds
        """
        self.host = host
        self.port = port
        self.timeout = timeout
        self.socket: Optional[socket.socket] = None
        self.connected = False
        self.handshake_complete = False
        
        # Peer state
        self.am_choking = True      # We are choking the peer
        self.am_interested = False  # We are interested in peer
        self.peer_choking = True    # Peer is choking us
        self.peer_interested = False # Peer is interested in us
    
    def connect(self) -> None:
        """Establish TCP connection to peer.
        
        Raises:
            ConnectionError: If connection fails
        """
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(self.timeout)
            self.socket.connect((self.host, self.port))
            self.connected = True
        except socket.error as e:
            raise ConnectionError(f"Failed to connect to {self.host}:{self.port}: {e}")
    
    def close(self) -> None:
        """Close the connection."""
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
            self.socket = None
        self.connected = False
        self.handshake_complete = False
    
    def send_handshake(self, infohash: bytes, peer_id: bytes) -> None:
        """Send handshake to peer.
        
        Args:
            infohash: 20-byte torrent infohash
            peer_id: 20-byte client peer ID
            
        Raises:
            ConnectionError: If send fails
        """
        if not self.connected:
            raise ConnectionError("Not connected")
        
        handshake = Handshake(infohash=infohash, peer_id=peer_id)
        data = handshake.encode()
        
        try:
            self.socket.sendall(data)
        except socket.error as e:
            raise ConnectionError(f"Failed to send handshake: {e}")
    
    def receive_handshake(self, expected_infohash: bytes) -> Handshake:
        """Receive and validate handshake from peer.
        
        Args:
            expected_infohash: Expected infohash to validate
            
        Returns:
            Parsed handshake
            
        Raises:
            HandshakeError: If handshake is invalid or infohash mismatch
            ConnectionError: If receive fails
        """
        if not self.connected:
            raise ConnectionError("Not connected")
        
        try:
            data = self._recv_exact(HANDSHAKE_LENGTH)
        except socket.error as e:
            raise ConnectionError(f"Failed to receive handshake: {e}")
        
        handshake = Handshake.decode(data)
        
        # Validate infohash matches
        if handshake.infohash != expected_infohash:
            raise HandshakeError(
                f"Infohash mismatch: expected {expected_infohash.hex()}, "
                f"got {handshake.infohash.hex()}"
            )
        
        self.handshake_complete = True
        return handshake
    
    def send_message(self, message: Message) -> None:
        """Send a message to peer.
        
        Args:
            message: Message to send
            
        Raises:
            ConnectionError: If send fails
        """
        if not self.connected:
            raise ConnectionError("Not connected")
        
        data = message.encode()
        
        try:
            self.socket.sendall(data)
        except socket.error as e:
            raise ConnectionError(f"Failed to send message: {e}")
    
    def receive_message(self) -> Message:
        """Receive a message from peer.
        
        Returns:
            Received message
            
        Raises:
            ConnectionError: If receive fails
            MessageError: If message is invalid
        """
        if not self.connected:
            raise ConnectionError("Not connected")
        
        try:
            # Read 4-byte length prefix
            length_data = self._recv_exact(4)
            length = struct.unpack('!I', length_data)[0]
            
            # Keep-alive has length 0
            if length == 0:
                return Message(message_id=None, payload=b'')
            
            # Read message data
            message_data = self._recv_exact(length)
            return Message.decode(length, message_data)
            
        except socket.error as e:
            raise ConnectionError(f"Failed to receive message: {e}")
    
    def _recv_exact(self, n: int) -> bytes:
        """Receive exactly n bytes from socket.
        
        Args:
            n: Number of bytes to receive
            
        Returns:
            Received data
            
        Raises:
            socket.error: If receive fails or connection closed
        """
        data = b''
        while len(data) < n:
            chunk = self.socket.recv(n - len(data))
            if not chunk:
                raise socket.error("Connection closed by peer")
            data += chunk
        return data
    
    def __enter__(self):
        """Context manager entry."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
        return False


# Message builder functions

def build_keep_alive() -> Message:
    """Build a keep-alive message (length=0)."""
    return Message(message_id=None, payload=b'')


def build_choke() -> Message:
    """Build a choke message."""
    return Message(message_id=MessageType.CHOKE, payload=b'')


def build_unchoke() -> Message:
    """Build an unchoke message."""
    return Message(message_id=MessageType.UNCHOKE, payload=b'')


def build_interested() -> Message:
    """Build an interested message."""
    return Message(message_id=MessageType.INTERESTED, payload=b'')


def build_not_interested() -> Message:
    """Build a not-interested message."""
    return Message(message_id=MessageType.NOT_INTERESTED, payload=b'')


def build_have(piece_index: int) -> Message:
    """Build a have message.
    
    Args:
        piece_index: Index of piece we have
        
    Returns:
        Have message
    """
    payload = struct.pack('!I', piece_index)
    return Message(message_id=MessageType.HAVE, payload=payload)


def build_bitfield(bitfield: bytes) -> Message:
    """Build a bitfield message.
    
    Args:
        bitfield: Bitfield representing which pieces we have
        
    Returns:
        Bitfield message
    """
    return Message(message_id=MessageType.BITFIELD, payload=bitfield)


def build_request(piece_index: int, begin: int, length: int) -> Message:
    """Build a request message.
    
    Args:
        piece_index: Index of piece
        begin: Byte offset within piece
        length: Block length in bytes (typically 16384)
        
    Returns:
        Request message
    """
    payload = struct.pack('!III', piece_index, begin, length)
    return Message(message_id=MessageType.REQUEST, payload=payload)


def build_piece(piece_index: int, begin: int, block: bytes) -> Message:
    """Build a piece message.
    
    Args:
        piece_index: Index of piece
        begin: Byte offset within piece
        block: Block data
        
    Returns:
        Piece message
    """
    payload = struct.pack('!II', piece_index, begin) + block
    return Message(message_id=MessageType.PIECE, payload=payload)


def build_cancel(piece_index: int, begin: int, length: int) -> Message:
    """Build a cancel message.
    
    Args:
        piece_index: Index of piece
        begin: Byte offset within piece
        length: Block length in bytes
        
    Returns:
        Cancel message
    """
    payload = struct.pack('!III', piece_index, begin, length)
    return Message(message_id=MessageType.CANCEL, payload=payload)


# Message parser functions

def parse_have(message: Message) -> int:
    """Parse a have message.
    
    Args:
        message: Have message
        
    Returns:
        Piece index
        
    Raises:
        MessageError: If message is invalid
    """
    if message.message_id != MessageType.HAVE:
        raise MessageError(f"Expected HAVE message, got {message.message_id}")
    
    if len(message.payload) != 4:
        raise MessageError(f"HAVE payload must be 4 bytes, got {len(message.payload)}")
    
    return struct.unpack('!I', message.payload)[0]


def parse_bitfield(message: Message) -> bytes:
    """Parse a bitfield message.
    
    Args:
        message: Bitfield message
        
    Returns:
        Bitfield bytes
        
    Raises:
        MessageError: If message is invalid
    """
    if message.message_id != MessageType.BITFIELD:
        raise MessageError(f"Expected BITFIELD message, got {message.message_id}")
    
    return message.payload


def parse_request(message: Message) -> Tuple[int, int, int]:
    """Parse a request message.
    
    Args:
        message: Request message
        
    Returns:
        Tuple of (piece_index, begin, length)
        
    Raises:
        MessageError: If message is invalid
    """
    if message.message_id != MessageType.REQUEST:
        raise MessageError(f"Expected REQUEST message, got {message.message_id}")
    
    if len(message.payload) != 12:
        raise MessageError(f"REQUEST payload must be 12 bytes, got {len(message.payload)}")
    
    return struct.unpack('!III', message.payload)


def parse_piece(message: Message) -> Tuple[int, int, bytes]:
    """Parse a piece message.
    
    Args:
        message: Piece message
        
    Returns:
        Tuple of (piece_index, begin, block_data)
        
    Raises:
        MessageError: If message is invalid
    """
    if message.message_id != MessageType.PIECE:
        raise MessageError(f"Expected PIECE message, got {message.message_id}")
    
    if len(message.payload) < 8:
        raise MessageError(f"PIECE payload must be at least 8 bytes, got {len(message.payload)}")
    
    piece_index, begin = struct.unpack('!II', message.payload[:8])
    block_data = message.payload[8:]
    
    return piece_index, begin, block_data


def parse_cancel(message: Message) -> Tuple[int, int, int]:
    """Parse a cancel message.
    
    Args:
        message: Cancel message
        
    Returns:
        Tuple of (piece_index, begin, length)
        
    Raises:
        MessageError: If message is invalid
    """
    if message.message_id != MessageType.CANCEL:
        raise MessageError(f"Expected CANCEL message, got {message.message_id}")
    
    if len(message.payload) != 12:
        raise MessageError(f"CANCEL payload must be 12 bytes, got {len(message.payload)}")
    
    return struct.unpack('!III', message.payload)
