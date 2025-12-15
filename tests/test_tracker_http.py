"""Tests for HTTP tracker module"""

import pytest
from bt.tracker_http import (
    generate_peer_id,
    urlencode_binary,
    decode_compact_peers,
    parse_tracker_response,
    TrackerResponse,
    TrackerError
)
from bt.bencode import bencode


class TestPeerIdGeneration:
    """Test peer ID generation"""
    
    def test_peer_id_length(self):
        """Peer ID must be exactly 20 bytes"""
        peer_id = generate_peer_id()
        assert len(peer_id) == 20
    
    def test_peer_id_format(self):
        """Peer ID should follow -PC0001-XXXXXXXXXXXX format"""
        peer_id = generate_peer_id()
        assert peer_id.startswith(b'-PC0001-')
        
        # Check that random part is 12 digits
        random_part = peer_id[8:]
        assert len(random_part) == 12
        assert random_part.isdigit()
    
    def test_peer_id_uniqueness(self):
        """Generated peer IDs should be different (probabilistically)"""
        peer_ids = [generate_peer_id() for _ in range(100)]
        # Should have at least 99 unique IDs out of 100
        assert len(set(peer_ids)) >= 99


class TestUrlEncoding:
    """Test URL encoding for binary data"""
    
    def test_urlencode_simple_bytes(self):
        """Test encoding simple bytes"""
        data = b'\x12\x34\x56'
        encoded = urlencode_binary(data)
        assert encoded == '%124V'
    
    def test_urlencode_infohash(self):
        """Test encoding a typical infohash"""
        # Infohash with various byte values
        infohash = bytes(range(20))
        encoded = urlencode_binary(infohash)
        
        # Should be URL-safe (no raw bytes)
        assert '%00' in encoded  # null byte encoded
        assert len(encoded) >= 20  # At least as long as input
    
    def test_urlencode_all_bytes(self):
        """Test that all byte values are encoded correctly"""
        # Test all possible byte values
        data = bytes(range(256))
        encoded = urlencode_binary(data)
        
        # Should not contain raw control characters or spaces
        assert ' ' not in encoded
        assert '\n' not in encoded
        assert '\x00' not in encoded


class TestCompactPeerDecoding:
    """Test compact peer format decoding"""
    
    def test_decode_single_peer(self):
        """Test decoding a single peer"""
        # IP: 192.168.1.100, Port: 6881
        # 192 = 0xC0, 168 = 0xA8, 1 = 0x01, 100 = 0x64
        # 6881 = 0x1AE1
        peer_bytes = b'\xc0\xa8\x01\x64\x1a\xe1'
        
        peers = decode_compact_peers(peer_bytes)
        assert len(peers) == 1
        assert peers[0] == ('192.168.1.100', 6881)
    
    def test_decode_multiple_peers(self):
        """Test decoding multiple peers"""
        # Peer 1: 10.0.0.1:8000
        peer1 = b'\x0a\x00\x00\x01\x1f\x40'
        # Peer 2: 127.0.0.1:6889
        peer2 = b'\x7f\x00\x00\x01\x1a\xe9'
        
        peers = decode_compact_peers(peer1 + peer2)
        assert len(peers) == 2
        assert peers[0] == ('10.0.0.1', 8000)
        assert peers[1] == ('127.0.0.1', 6889)
    
    def test_decode_empty_peers(self):
        """Test decoding empty peer list"""
        peers = decode_compact_peers(b'')
        assert peers == []
    
    def test_decode_invalid_length(self):
        """Test error on invalid peer data length"""
        # 7 bytes (not multiple of 6)
        with pytest.raises(TrackerError, match="multiple of 6"):
            decode_compact_peers(b'\x01\x02\x03\x04\x05\x06\x07')
    
    def test_decode_various_ips(self):
        """Test decoding various IP addresses"""
        test_cases = [
            (b'\x00\x00\x00\x00\x00\x50', ('0.0.0.0', 80)),
            (b'\xff\xff\xff\xff\xff\xff', ('255.255.255.255', 65535)),
            (b'\xac\x10\x01\x01\x00\x00', ('172.16.1.1', 0)),
        ]
        
        for peer_bytes, expected in test_cases:
            peers = decode_compact_peers(peer_bytes)
            assert peers[0] == expected


class TestTrackerResponseParsing:
    """Test tracker response parsing"""
    
    def test_parse_minimal_response(self):
        """Test parsing minimal valid response"""
        response_dict = {
            b'interval': 1800,
            b'peers': b'\xc0\xa8\x01\x01\x1a\xe1'  # 192.168.1.1:6881
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        
        assert result.interval == 1800
        assert len(result.peers) == 1
        assert result.peers[0] == ('192.168.1.1', 6881)
        assert result.complete is None
        assert result.incomplete is None
    
    def test_parse_full_response(self):
        """Test parsing response with all fields"""
        response_dict = {
            b'interval': 900,
            b'complete': 50,
            b'incomplete': 10,
            b'tracker id': b'tracker123',
            b'peers': b'\x7f\x00\x00\x01\x1a\xe1'
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        
        assert result.interval == 900
        assert result.complete == 50
        assert result.incomplete == 10
        assert result.tracker_id == b'tracker123'
        assert len(result.peers) == 1
    
    def test_parse_multiple_peers(self):
        """Test parsing response with multiple peers"""
        peers_data = (
            b'\xc0\xa8\x01\x01\x1a\xe1' +  # 192.168.1.1:6881
            b'\xc0\xa8\x01\x02\x1a\xe2' +  # 192.168.1.2:6882
            b'\xc0\xa8\x01\x03\x1a\xe3'    # 192.168.1.3:6883
        )
        
        response_dict = {
            b'interval': 1800,
            b'peers': peers_data
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        assert len(result.peers) == 3
        assert result.peers[0][0] == '192.168.1.1'
        assert result.peers[1][1] == 6882
        assert result.peers[2] == ('192.168.1.3', 6883)
    
    def test_parse_failure_response(self):
        """Test parsing failure response"""
        response_dict = {
            b'failure reason': b'Invalid infohash'
        }
        response_bytes = bencode(response_dict)
        
        with pytest.raises(TrackerError, match="Invalid infohash"):
            parse_tracker_response(response_bytes)
    
    def test_parse_missing_interval(self):
        """Test error on missing interval"""
        response_dict = {
            b'peers': b'\x7f\x00\x00\x01\x1a\xe1'
        }
        response_bytes = bencode(response_dict)
        
        with pytest.raises(TrackerError, match="Missing 'interval'"):
            parse_tracker_response(response_bytes)
    
    def test_parse_missing_peers(self):
        """Test error on missing peers"""
        response_dict = {
            b'interval': 1800
        }
        response_bytes = bencode(response_dict)
        
        with pytest.raises(TrackerError, match="Missing 'peers'"):
            parse_tracker_response(response_bytes)
    
    def test_parse_invalid_interval(self):
        """Test error on invalid interval"""
        response_dict = {
            b'interval': 0,
            b'peers': b''
        }
        response_bytes = bencode(response_dict)
        
        with pytest.raises(TrackerError, match="Invalid interval"):
            parse_tracker_response(response_bytes)
    
    def test_parse_malformed_bencode(self):
        """Test error on malformed bencoded data"""
        with pytest.raises(TrackerError, match="Failed to decode"):
            parse_tracker_response(b'not valid bencode')
    
    def test_parse_non_dict_response(self):
        """Test error when response is not a dictionary"""
        response_bytes = bencode([1, 2, 3])
        
        with pytest.raises(TrackerError, match="must be a dictionary"):
            parse_tracker_response(response_bytes)
    
    def test_parse_dict_format_peers(self):
        """Test parsing non-compact (dictionary) peer format"""
        response_dict = {
            b'interval': 1800,
            b'peers': [
                {b'ip': b'192.168.1.1', b'port': 6881, b'peer id': b'peer1'},
                {b'ip': b'192.168.1.2', b'port': 6882, b'peer id': b'peer2'}
            ]
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        assert len(result.peers) == 2
        assert result.peers[0] == ('192.168.1.1', 6881)
        assert result.peers[1] == ('192.168.1.2', 6882)


class TestEdgeCases:
    """Test edge cases and error conditions"""
    
    def test_zero_peers(self):
        """Test response with zero peers"""
        response_dict = {
            b'interval': 1800,
            b'peers': b''  # Empty peer list
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        assert result.peers == []
    
    def test_large_interval(self):
        """Test with large interval value"""
        response_dict = {
            b'interval': 86400,  # 24 hours
            b'peers': b''
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        assert result.interval == 86400
    
    def test_optional_fields_wrong_type(self):
        """Test that wrong types in optional fields are ignored"""
        response_dict = {
            b'interval': 1800,
            b'peers': b'',
            b'complete': b'not an int',  # Wrong type
            b'incomplete': [1, 2, 3],     # Wrong type
            b'tracker id': 123             # Wrong type
        }
        response_bytes = bencode(response_dict)
        
        result = parse_tracker_response(response_bytes)
        # Should parse successfully, ignoring invalid optional fields
        assert result.complete is None
        assert result.incomplete is None
        assert result.tracker_id is None


class TestIntegration:
    """Integration tests combining multiple components"""
    
    def test_full_workflow_simulation(self):
        """Simulate full announce workflow"""
        # Generate peer ID
        peer_id = generate_peer_id()
        assert len(peer_id) == 20
        
        # Simulate infohash
        infohash = b'A' * 20
        
        # Encode for URL
        encoded_hash = urlencode_binary(infohash)
        assert '%41' in encoded_hash or 'A' in encoded_hash
        
        # Simulate tracker response
        tracker_response = {
            b'interval': 1800,
            b'complete': 100,
            b'incomplete': 50,
            b'peers': (
                b'\xc0\xa8\x01\x0a\x1a\xe1' +
                b'\xc0\xa8\x01\x0b\x1a\xe2' +
                b'\xc0\xa8\x01\x0c\x1a\xe3'
            )
        }
        
        # Parse response
        result = parse_tracker_response(bencode(tracker_response))
        
        assert result.interval == 1800
        assert result.complete == 100
        assert result.incomplete == 50
        assert len(result.peers) == 3
        
        # Verify peer addresses
        assert result.peers[0] == ('192.168.1.10', 6881)
        assert result.peers[1] == ('192.168.1.11', 6882)
        assert result.peers[2] == ('192.168.1.12', 6883)
