"""Tests for peer wire protocol"""

import pytest
import struct
from unittest.mock import Mock, patch, MagicMock

from bt.wire import (
    Handshake,
    Message,
    PeerConnection,
    MessageType,
    HandshakeError,
    ConnectionError,
    MessageError,
    PROTOCOL_STRING,
    PROTOCOL_STRING_LENGTH,
    HANDSHAKE_LENGTH,
    # Message builders
    build_keep_alive,
    build_choke,
    build_unchoke,
    build_interested,
    build_not_interested,
    build_have,
    build_bitfield,
    build_request,
    build_piece,
    build_cancel,
    # Message parsers
    parse_have,
    parse_bitfield,
    parse_request,
    parse_piece,
    parse_cancel,
)


class TestHandshake:
    """Test handshake encoding and decoding"""
    
    def test_handshake_creation(self):
        """Test creating a valid handshake"""
        infohash = b'X' * 20
        peer_id = b'Y' * 20
        
        handshake = Handshake(infohash=infohash, peer_id=peer_id)
        
        assert handshake.infohash == infohash
        assert handshake.peer_id == peer_id
        assert handshake.reserved == b'\x00' * 8
    
    def test_handshake_invalid_infohash_length(self):
        """Test error with invalid infohash length"""
        with pytest.raises(ValueError, match="infohash must be 20 bytes"):
            Handshake(infohash=b'X' * 19, peer_id=b'Y' * 20)
    
    def test_handshake_invalid_peer_id_length(self):
        """Test error with invalid peer_id length"""
        with pytest.raises(ValueError, match="peer_id must be 20 bytes"):
            Handshake(infohash=b'X' * 20, peer_id=b'Y' * 21)
    
    def test_handshake_encode(self):
        """Test handshake encoding"""
        infohash = b'A' * 20
        peer_id = b'B' * 20
        
        handshake = Handshake(infohash=infohash, peer_id=peer_id)
        encoded = handshake.encode()
        
        # Check total length
        assert len(encoded) == HANDSHAKE_LENGTH
        
        # Check components
        assert encoded[0] == PROTOCOL_STRING_LENGTH
        assert encoded[1:20] == PROTOCOL_STRING
        assert encoded[20:28] == b'\x00' * 8  # reserved
        assert encoded[28:48] == infohash
        assert encoded[48:68] == peer_id
    
    def test_handshake_decode(self):
        """Test handshake decoding"""
        infohash = b'C' * 20
        peer_id = b'D' * 20
        
        # Build handshake bytes manually
        data = (
            struct.pack('B', PROTOCOL_STRING_LENGTH) +
            PROTOCOL_STRING +
            b'\x00' * 8 +
            infohash +
            peer_id
        )
        
        handshake = Handshake.decode(data)
        
        assert handshake.infohash == infohash
        assert handshake.peer_id == peer_id
        assert handshake.reserved == b'\x00' * 8
    
    def test_handshake_decode_invalid_length(self):
        """Test error decoding wrong length handshake"""
        with pytest.raises(HandshakeError, match="must be 68 bytes"):
            Handshake.decode(b'X' * 50)
    
    def test_handshake_decode_invalid_pstrlen(self):
        """Test error decoding invalid protocol string length"""
        data = struct.pack('B', 20) + b'X' * 67
        
        with pytest.raises(HandshakeError, match="Protocol string length"):
            Handshake.decode(data)
    
    def test_handshake_decode_invalid_protocol(self):
        """Test error decoding invalid protocol string"""
        data = (
            struct.pack('B', PROTOCOL_STRING_LENGTH) +
            b'Invalid Protocol!!!' +
            b'\x00' * 8 +
            b'X' * 20 +
            b'Y' * 20
        )
        
        with pytest.raises(HandshakeError, match="Invalid protocol string"):
            Handshake.decode(data)
    
    def test_handshake_roundtrip(self):
        """Test encoding then decoding"""
        infohash = b'E' * 20
        peer_id = b'F' * 20
        
        original = Handshake(infohash=infohash, peer_id=peer_id)
        encoded = original.encode()
        decoded = Handshake.decode(encoded)
        
        assert decoded.infohash == original.infohash
        assert decoded.peer_id == original.peer_id
        assert decoded.reserved == original.reserved


class TestMessage:
    """Test message encoding and decoding"""
    
    def test_keep_alive_encode(self):
        """Test keep-alive message encoding"""
        msg = Message(message_id=None, payload=b'')
        encoded = msg.encode()
        
        # Keep-alive is just length=0
        assert encoded == struct.pack('!I', 0)
        assert len(encoded) == 4
    
    def test_choke_encode(self):
        """Test choke message encoding"""
        msg = Message(message_id=MessageType.CHOKE, payload=b'')
        encoded = msg.encode()
        
        # Length=1, message_id=0
        assert encoded == struct.pack('!IB', 1, 0)
    
    def test_have_encode(self):
        """Test have message encoding"""
        payload = struct.pack('!I', 42)
        msg = Message(message_id=MessageType.HAVE, payload=payload)
        encoded = msg.encode()
        
        # Length=5 (1 byte id + 4 bytes payload)
        assert encoded == struct.pack('!IBI', 5, MessageType.HAVE, 42)
    
    def test_message_decode_keep_alive(self):
        """Test decoding keep-alive"""
        msg = Message.decode(0, b'')
        
        assert msg.message_id is None
        assert msg.payload == b''
    
    def test_message_decode_choke(self):
        """Test decoding choke message"""
        data = struct.pack('B', MessageType.CHOKE)
        msg = Message.decode(1, data)
        
        assert msg.message_id == MessageType.CHOKE
        assert msg.payload == b''
    
    def test_message_decode_have(self):
        """Test decoding have message"""
        data = struct.pack('!BI', MessageType.HAVE, 99)
        msg = Message.decode(5, data)
        
        assert msg.message_id == MessageType.HAVE
        assert len(msg.payload) == 4
    
    def test_message_decode_length_mismatch(self):
        """Test error when data length doesn't match prefix"""
        with pytest.raises(MessageError, match="length .* doesn't match"):
            Message.decode(10, b'X' * 5)
    
    def test_message_roundtrip(self):
        """Test encoding then decoding"""
        original = Message(message_id=MessageType.INTERESTED, payload=b'')
        encoded = original.encode()
        
        # Decode by parsing length prefix
        length = struct.unpack('!I', encoded[:4])[0]
        decoded = Message.decode(length, encoded[4:])
        
        assert decoded.message_id == original.message_id
        assert decoded.payload == original.payload


class TestMessageBuilders:
    """Test message builder functions"""
    
    def test_build_keep_alive(self):
        """Test keep-alive builder"""
        msg = build_keep_alive()
        assert msg.message_id is None
        assert msg.payload == b''
    
    def test_build_choke(self):
        """Test choke builder"""
        msg = build_choke()
        assert msg.message_id == MessageType.CHOKE
        assert msg.payload == b''
    
    def test_build_unchoke(self):
        """Test unchoke builder"""
        msg = build_unchoke()
        assert msg.message_id == MessageType.UNCHOKE
        assert msg.payload == b''
    
    def test_build_interested(self):
        """Test interested builder"""
        msg = build_interested()
        assert msg.message_id == MessageType.INTERESTED
        assert msg.payload == b''
    
    def test_build_not_interested(self):
        """Test not-interested builder"""
        msg = build_not_interested()
        assert msg.message_id == MessageType.NOT_INTERESTED
        assert msg.payload == b''
    
    def test_build_have(self):
        """Test have builder"""
        msg = build_have(piece_index=123)
        assert msg.message_id == MessageType.HAVE
        assert struct.unpack('!I', msg.payload)[0] == 123
    
    def test_build_bitfield(self):
        """Test bitfield builder"""
        bitfield_data = b'\xff\x80'
        msg = build_bitfield(bitfield_data)
        assert msg.message_id == MessageType.BITFIELD
        assert msg.payload == bitfield_data
    
    def test_build_request(self):
        """Test request builder"""
        msg = build_request(piece_index=10, begin=16384, length=16384)
        assert msg.message_id == MessageType.REQUEST
        
        piece_idx, begin, length = struct.unpack('!III', msg.payload)
        assert piece_idx == 10
        assert begin == 16384
        assert length == 16384
    
    def test_build_piece(self):
        """Test piece builder"""
        block_data = b'X' * 100
        msg = build_piece(piece_index=5, begin=0, block=block_data)
        assert msg.message_id == MessageType.PIECE
        
        piece_idx, begin = struct.unpack('!II', msg.payload[:8])
        assert piece_idx == 5
        assert begin == 0
        assert msg.payload[8:] == block_data
    
    def test_build_cancel(self):
        """Test cancel builder"""
        msg = build_cancel(piece_index=7, begin=8192, length=8192)
        assert msg.message_id == MessageType.CANCEL
        
        piece_idx, begin, length = struct.unpack('!III', msg.payload)
        assert piece_idx == 7
        assert begin == 8192
        assert length == 8192


class TestMessageParsers:
    """Test message parser functions"""
    
    def test_parse_have(self):
        """Test have parser"""
        msg = build_have(piece_index=456)
        piece_index = parse_have(msg)
        assert piece_index == 456
    
    def test_parse_have_wrong_type(self):
        """Test have parser with wrong message type"""
        msg = build_choke()
        with pytest.raises(MessageError, match="Expected HAVE message"):
            parse_have(msg)
    
    def test_parse_have_invalid_payload(self):
        """Test have parser with invalid payload length"""
        msg = Message(message_id=MessageType.HAVE, payload=b'XX')
        with pytest.raises(MessageError, match="HAVE payload must be 4 bytes"):
            parse_have(msg)
    
    def test_parse_bitfield(self):
        """Test bitfield parser"""
        bitfield_data = b'\xff\x00\x80'
        msg = build_bitfield(bitfield_data)
        parsed = parse_bitfield(msg)
        assert parsed == bitfield_data
    
    def test_parse_bitfield_wrong_type(self):
        """Test bitfield parser with wrong message type"""
        msg = build_interested()
        with pytest.raises(MessageError, match="Expected BITFIELD message"):
            parse_bitfield(msg)
    
    def test_parse_request(self):
        """Test request parser"""
        msg = build_request(piece_index=20, begin=32768, length=16384)
        piece_idx, begin, length = parse_request(msg)
        
        assert piece_idx == 20
        assert begin == 32768
        assert length == 16384
    
    def test_parse_request_wrong_type(self):
        """Test request parser with wrong message type"""
        msg = build_unchoke()
        with pytest.raises(MessageError, match="Expected REQUEST message"):
            parse_request(msg)
    
    def test_parse_request_invalid_payload(self):
        """Test request parser with invalid payload"""
        msg = Message(message_id=MessageType.REQUEST, payload=b'XXXX')
        with pytest.raises(MessageError, match="REQUEST payload must be 12 bytes"):
            parse_request(msg)
    
    def test_parse_piece(self):
        """Test piece parser"""
        block_data = b'TEST_BLOCK_DATA'
        msg = build_piece(piece_index=15, begin=49152, block=block_data)
        piece_idx, begin, block = parse_piece(msg)
        
        assert piece_idx == 15
        assert begin == 49152
        assert block == block_data
    
    def test_parse_piece_wrong_type(self):
        """Test piece parser with wrong message type"""
        msg = build_not_interested()
        with pytest.raises(MessageError, match="Expected PIECE message"):
            parse_piece(msg)
    
    def test_parse_piece_invalid_payload(self):
        """Test piece parser with payload too short"""
        msg = Message(message_id=MessageType.PIECE, payload=b'SHORT')
        with pytest.raises(MessageError, match="PIECE payload must be at least 8 bytes"):
            parse_piece(msg)
    
    def test_parse_cancel(self):
        """Test cancel parser"""
        msg = build_cancel(piece_index=30, begin=0, length=16384)
        piece_idx, begin, length = parse_cancel(msg)
        
        assert piece_idx == 30
        assert begin == 0
        assert length == 16384
    
    def test_parse_cancel_wrong_type(self):
        """Test cancel parser with wrong message type"""
        msg = build_have(5)
        with pytest.raises(MessageError, match="Expected CANCEL message"):
            parse_cancel(msg)
    
    def test_parse_cancel_invalid_payload(self):
        """Test cancel parser with invalid payload"""
        msg = Message(message_id=MessageType.CANCEL, payload=b'INVALID')
        with pytest.raises(MessageError, match="CANCEL payload must be 12 bytes"):
            parse_cancel(msg)


class TestPeerConnection:
    """Test peer connection management"""
    
    def test_connection_init(self):
        """Test connection initialization"""
        conn = PeerConnection('192.168.1.1', 6881, timeout=5.0)
        
        assert conn.host == '192.168.1.1'
        assert conn.port == 6881
        assert conn.timeout == 5.0
        assert not conn.connected
        assert not conn.handshake_complete
        assert conn.am_choking
        assert not conn.am_interested
        assert conn.peer_choking
        assert not conn.peer_interested
    
    @patch('socket.socket')
    def test_connect_success(self, mock_socket_class):
        """Test successful connection"""
        mock_sock = MagicMock()
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        assert conn.connected
        mock_sock.settimeout.assert_called_once()
        mock_sock.connect.assert_called_once_with(('10.0.0.1', 8000))
    
    @patch('socket.socket')
    def test_connect_failure(self, mock_socket_class):
        """Test connection failure"""
        mock_sock = MagicMock()
        mock_sock.connect.side_effect = OSError("Connection refused")
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        
        with pytest.raises(ConnectionError, match="Failed to connect"):
            conn.connect()
    
    def test_close(self):
        """Test closing connection"""
        conn = PeerConnection('10.0.0.1', 8000)
        mock_sock = MagicMock()
        conn.socket = mock_sock
        conn.connected = True
        conn.handshake_complete = True
        
        conn.close()
        
        assert not conn.connected
        assert not conn.handshake_complete
        mock_sock.close.assert_called_once()
    
    @patch('socket.socket')
    def test_send_handshake(self, mock_socket_class):
        """Test sending handshake"""
        mock_sock = MagicMock()
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        infohash = b'X' * 20
        peer_id = b'Y' * 20
        
        conn.send_handshake(infohash, peer_id)
        
        # Verify sendall was called with 68 bytes
        call_args = mock_sock.sendall.call_args[0][0]
        assert len(call_args) == HANDSHAKE_LENGTH
    
    @patch('socket.socket')
    def test_receive_handshake_success(self, mock_socket_class):
        """Test receiving valid handshake"""
        infohash = b'Z' * 20
        peer_id = b'W' * 20
        
        handshake_data = Handshake(infohash=infohash, peer_id=peer_id).encode()
        
        mock_sock = MagicMock()
        mock_sock.recv.return_value = handshake_data
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        received = conn.receive_handshake(expected_infohash=infohash)
        
        assert received.infohash == infohash
        assert received.peer_id == peer_id
        assert conn.handshake_complete
    
    @patch('socket.socket')
    def test_receive_handshake_infohash_mismatch(self, mock_socket_class):
        """Test receiving handshake with wrong infohash"""
        infohash = b'A' * 20
        wrong_infohash = b'B' * 20
        peer_id = b'C' * 20
        
        handshake_data = Handshake(infohash=infohash, peer_id=peer_id).encode()
        
        mock_sock = MagicMock()
        mock_sock.recv.return_value = handshake_data
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        with pytest.raises(HandshakeError, match="Infohash mismatch"):
            conn.receive_handshake(expected_infohash=wrong_infohash)
    
    @patch('socket.socket')
    def test_send_message(self, mock_socket_class):
        """Test sending a message"""
        mock_sock = MagicMock()
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        msg = build_interested()
        conn.send_message(msg)
        
        # Verify sendall was called
        assert mock_sock.sendall.called
    
    @patch('socket.socket')
    def test_receive_message(self, mock_socket_class):
        """Test receiving a message"""
        # Build a choke message
        msg_data = build_choke().encode()
        
        mock_sock = MagicMock()
        # First recv returns length, second returns message
        mock_sock.recv.side_effect = [msg_data[:4], msg_data[4:]]
        mock_socket_class.return_value = mock_sock
        
        conn = PeerConnection('10.0.0.1', 8000)
        conn.connect()
        
        received = conn.receive_message()
        
        assert received.message_id == MessageType.CHOKE
        assert received.payload == b''
    
    @patch('socket.socket')
    def test_context_manager(self, mock_socket_class):
        """Test using connection as context manager"""
        mock_sock = MagicMock()
        mock_socket_class.return_value = mock_sock
        
        with PeerConnection('10.0.0.1', 8000) as conn:
            assert conn.connected
        
        # Should be closed after exiting context
        mock_sock.close.assert_called_once()
