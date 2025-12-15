"""Tests for UDP tracker module"""

import pytest
import struct
from unittest.mock import Mock, patch, MagicMock

from bt.tracker_udp import (
    UDPTracker,
    announce_udp,
    PROTOCOL_ID,
    ACTION_CONNECT,
    ACTION_ANNOUNCE,
    EVENT_STARTED,
    EVENT_COMPLETED,
    EVENT_STOPPED
)
from bt.tracker_http import TrackerError


class TestUDPTrackerInit:
    """Test UDP tracker initialization"""
    
    def test_parse_udp_url(self):
        """Test parsing UDP tracker URL"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        assert tracker.host == 'tracker.example.com'
        assert tracker.port == 6969
    
    def test_parse_udp_url_default_port(self):
        """Test default port if not specified"""
        tracker = UDPTracker('udp://tracker.example.com')
        assert tracker.host == 'tracker.example.com'
        assert tracker.port == 80
    
    def test_reject_non_udp_url(self):
        """Test rejection of non-UDP URLs"""
        with pytest.raises(TrackerError, match="Not a UDP URL"):
            UDPTracker('http://tracker.example.com')
    
    def test_invalid_url(self):
        """Test rejection of invalid URL"""
        with pytest.raises(TrackerError, match="Invalid UDP tracker URL"):
            UDPTracker('udp://')


class TestTransactionID:
    """Test transaction ID generation"""
    
    def test_transaction_id_range(self):
        """Transaction ID should be 32-bit unsigned integer"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        
        for _ in range(100):
            tid = tracker._generate_transaction_id()
            assert 0 <= tid < 2**32
    
    def test_transaction_id_uniqueness(self):
        """Transaction IDs should vary"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tids = [tracker._generate_transaction_id() for _ in range(100)]
        
        # Should have at least 95 unique values
        assert len(set(tids)) >= 95


class TestConnectProtocol:
    """Test UDP connect protocol"""
    
    def test_connect_request_format(self):
        """Test connect request is formatted correctly"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        
        # Mock socket
        mock_sock = MagicMock()
        
        # Build expected response
        transaction_id = 12345
        connection_id = 0x123456789ABCDEF0
        response = struct.pack('!IIQ', ACTION_CONNECT, transaction_id, connection_id)
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=transaction_id):
                tracker.connect()
        
        # Verify request was sent
        assert mock_sock.sendto.called
        request, addr = mock_sock.sendto.call_args[0]
        
        # Check request format (16 bytes)
        assert len(request) == 16
        
        # Parse request
        protocol_id, action, tid = struct.unpack('!QII', request)
        assert protocol_id == PROTOCOL_ID
        assert action == ACTION_CONNECT
        assert tid == transaction_id
    
    def test_connect_response_parsing(self):
        """Test parsing connect response"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        
        transaction_id = 54321
        connection_id = 0xDEADBEEFCAFEBABE
        
        # Build response
        response = struct.pack('!IIQ', ACTION_CONNECT, transaction_id, connection_id)
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=transaction_id):
                tracker.connect()
        
        assert tracker.connection_id == connection_id
        assert tracker.connection_expiry > 0
    
    def test_connect_transaction_id_mismatch(self):
        """Test error on transaction ID mismatch"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        
        # Response with wrong transaction ID
        response = struct.pack('!IIQ', ACTION_CONNECT, 99999, 0x1234)
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=12345):
                with pytest.raises(TrackerError, match="Transaction ID mismatch"):
                    tracker.connect()
    
    def test_connect_invalid_response_length(self):
        """Test error on invalid response length"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        
        # Too short response
        response = b'short'
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with pytest.raises(TrackerError, match="Invalid connect response length"):
                tracker.connect()


class TestAnnounceProtocol:
    """Test UDP announce protocol"""
    
    def test_announce_request_format(self):
        """Test announce request is formatted correctly"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = 0xABCDEF0123456789
        tracker.connection_expiry = float('inf')  # Never expire
        
        infohash = b'A' * 20
        peer_id = b'B' * 20
        
        mock_sock = MagicMock()
        transaction_id = 11111
        
        # Build announce response
        response = struct.pack(
            '!IIIII',
            ACTION_ANNOUNCE,
            transaction_id,
            1800,  # interval
            10,    # leechers
            50     # seeders
        )
        # No peers
        
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=transaction_id):
                tracker.announce(
                    infohash=infohash,
                    peer_id=peer_id,
                    downloaded=100,
                    uploaded=200,
                    left=1000,
                    port=6881,
                    event='started'
                )
        
        # Verify request
        request, addr = mock_sock.sendto.call_args[0]
        assert len(request) == 98  # Must be exactly 98 bytes
        
        # Parse and verify fields
        (conn_id, action, tid, ih, pid, dl, lf, ul, ev, ip, key, nw, prt) = struct.unpack(
            '!QII20s20sQQQIIIiH',
            request
        )
        
        assert conn_id == tracker.connection_id
        assert action == ACTION_ANNOUNCE
        assert tid == transaction_id
        assert ih == infohash
        assert pid == peer_id
        assert dl == 100
        assert ul == 200
        assert lf == 1000
        assert ev == EVENT_STARTED
        assert prt == 6881
    
    def test_announce_response_parsing(self):
        """Test parsing announce response"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = 0x1234567890ABCDEF
        tracker.connection_expiry = float('inf')
        
        transaction_id = 22222
        
        # Build response with 2 peers
        peer1 = b'\xc0\xa8\x01\x01\x1a\xe1'  # 192.168.1.1:6881
        peer2 = b'\xc0\xa8\x01\x02\x1a\xe2'  # 192.168.1.2:6882
        
        response = struct.pack(
            '!IIIII',
            ACTION_ANNOUNCE,
            transaction_id,
            1800,  # interval
            5,     # leechers
            25     # seeders
        ) + peer1 + peer2
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=transaction_id):
                result = tracker.announce(
                    infohash=b'X' * 20,
                    peer_id=b'Y' * 20,
                    downloaded=0,
                    uploaded=0,
                    left=1000000,
                    port=6881
                )
        
        assert result.interval == 1800
        assert result.incomplete == 5
        assert result.complete == 25
        assert len(result.peers) == 2
        assert result.peers[0] == ('192.168.1.1', 6881)
        assert result.peers[1] == ('192.168.1.2', 6882)
    
    def test_announce_auto_reconnect(self):
        """Test automatic reconnection when connection expires"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = None  # Not connected
        
        mock_sock = MagicMock()
        
        # First call: connect response
        connect_tid = 33333
        connection_id = 0x9876543210FEDCBA
        connect_response = struct.pack('!IIQ', ACTION_CONNECT, connect_tid, connection_id)
        
        # Second call: announce response
        announce_tid = 44444
        announce_response = struct.pack('!IIIII', ACTION_ANNOUNCE, announce_tid, 1800, 0, 0)
        
        mock_sock.recvfrom.side_effect = [
            (connect_response, ('127.0.0.1', 6969)),
            (announce_response, ('127.0.0.1', 6969))
        ]
        
        tid_sequence = [connect_tid, announce_tid]
        tid_iter = iter(tid_sequence)
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', side_effect=lambda: next(tid_iter)):
                tracker.announce(
                    infohash=b'T' * 20,
                    peer_id=b'P' * 20,
                    downloaded=0,
                    uploaded=0,
                    left=1000,
                    port=6881
                )
        
        # Should have called sendto twice (connect + announce)
        assert mock_sock.sendto.call_count == 2
        assert tracker.connection_id == connection_id


class TestEventConversion:
    """Test event string to integer conversion"""
    
    def test_event_started(self):
        """Test 'started' event conversion"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = 0x1234
        tracker.connection_expiry = float('inf')
        
        mock_sock = MagicMock()
        tid = 55555
        response = struct.pack('!IIIII', ACTION_ANNOUNCE, tid, 1800, 0, 0)
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=tid):
                tracker.announce(
                    infohash=b'X' * 20,
                    peer_id=b'Y' * 20,
                    downloaded=0,
                    uploaded=0,
                    left=1000,
                    event='started'
                )
        
        request = mock_sock.sendto.call_args[0][0]
        event_value = struct.unpack('!I', request[80:84])[0]
        assert event_value == EVENT_STARTED
    
    def test_event_completed(self):
        """Test 'completed' event conversion"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = 0x1234
        tracker.connection_expiry = float('inf')
        
        mock_sock = MagicMock()
        tid = 66666
        response = struct.pack('!IIIII', ACTION_ANNOUNCE, tid, 1800, 0, 0)
        mock_sock.recvfrom.return_value = (response, ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with patch.object(tracker, '_generate_transaction_id', return_value=tid):
                tracker.announce(
                    infohash=b'X' * 20,
                    peer_id=b'Y' * 20,
                    downloaded=0,
                    uploaded=0,
                    left=0,
                    event='completed'
                )
        
        request = mock_sock.sendto.call_args[0][0]
        event_value = struct.unpack('!I', request[80:84])[0]
        assert event_value == EVENT_COMPLETED


class TestErrorHandling:
    """Test error handling"""
    
    def test_connect_timeout(self):
        """Test timeout handling during connect"""
        tracker = UDPTracker('udp://tracker.example.com:6969', timeout=0.1)
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.side_effect = TimeoutError()
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with pytest.raises(TrackerError, match="timeout"):
                tracker.connect()
    
    def test_announce_invalid_response_length(self):
        """Test error on invalid announce response length"""
        tracker = UDPTracker('udp://tracker.example.com:6969')
        tracker.connection_id = 0x1234
        tracker.connection_expiry = float('inf')
        
        mock_sock = MagicMock()
        mock_sock.recvfrom.return_value = (b'short', ('127.0.0.1', 6969))
        
        with patch.object(tracker, '_create_socket', return_value=mock_sock):
            with pytest.raises(TrackerError, match="Invalid announce response length"):
                tracker.announce(
                    infohash=b'X' * 20,
                    peer_id=b'Y' * 20,
                    downloaded=0,
                    uploaded=0,
                    left=1000
                )
