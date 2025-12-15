"""Tests for unified tracker interface"""

import pytest
from unittest.mock import patch, MagicMock

from bt.tracker import (
    announce,
    announce_with_fallback,
    announce_simple_with_fallback,
    TrackerResponse,
    TrackerError
)


class TestProtocolDetection:
    """Test automatic protocol detection"""
    
    def test_http_protocol(self):
        """Test HTTP protocol is detected"""
        with patch('bt.tracker.announce_http') as mock_http:
            mock_http.return_value = TrackerResponse(
                interval=1800,
                peers=[('192.168.1.1', 6881)],
                complete=10,
                incomplete=5
            )
            
            result = announce(
                announce_url='http://tracker.example.com/announce',
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            assert mock_http.called
            assert len(result.peers) == 1
    
    def test_https_protocol(self):
        """Test HTTPS protocol is detected"""
        with patch('bt.tracker.announce_http') as mock_http:
            mock_http.return_value = TrackerResponse(
                interval=1800,
                peers=[],
                complete=0,
                incomplete=0
            )
            
            announce(
                announce_url='https://tracker.example.com/announce',
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            assert mock_http.called
    
    def test_udp_protocol(self):
        """Test UDP protocol is detected"""
        with patch('bt.tracker.announce_udp') as mock_udp:
            mock_udp.return_value = TrackerResponse(
                interval=1800,
                peers=[('10.0.0.1', 8000)],
                complete=20,
                incomplete=3
            )
            
            result = announce(
                announce_url='udp://tracker.example.com:6969',
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            assert mock_udp.called
            assert result.peers[0] == ('10.0.0.1', 8000)
    
    def test_unsupported_protocol(self):
        """Test error on unsupported protocol"""
        with pytest.raises(TrackerError, match="Unsupported tracker protocol"):
            announce(
                announce_url='wss://tracker.example.com',
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )


class TestFallbackLogic:
    """Test fallback to multiple trackers"""
    
    def test_first_tracker_succeeds(self):
        """Test when first tracker works"""
        trackers = [
            'http://tracker1.example.com/announce',
            'http://tracker2.example.com/announce',
            'udp://tracker3.example.com:6969'
        ]
        
        expected_response = TrackerResponse(
            interval=1800,
            peers=[('192.168.1.1', 6881)],
            complete=10,
            incomplete=5
        )
        
        with patch('bt.tracker.announce') as mock_announce:
            mock_announce.return_value = expected_response
            
            result, successful_url = announce_with_fallback(
                tracker_urls=trackers,
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            # Should only call once (first tracker succeeded)
            assert mock_announce.call_count == 1
            assert successful_url == trackers[0]
            assert result == expected_response
    
    def test_fallback_to_second_tracker(self):
        """Test fallback when first tracker fails"""
        trackers = [
            'http://tracker1.example.com/announce',
            'http://tracker2.example.com/announce',
            'udp://tracker3.example.com:6969'
        ]
        
        expected_response = TrackerResponse(
            interval=900,
            peers=[('10.0.0.1', 8000)],
            complete=5,
            incomplete=2
        )
        
        call_count = [0]
        
        def mock_announce_func(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # First tracker fails
                raise TrackerError("Tracker 1 timeout")
            else:
                # Second tracker succeeds
                return expected_response
        
        with patch('bt.tracker.announce', side_effect=mock_announce_func):
            result, successful_url = announce_with_fallback(
                tracker_urls=trackers,
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            assert call_count[0] == 2
            assert successful_url == trackers[1]
            assert result == expected_response
    
    def test_all_trackers_fail(self):
        """Test when all trackers fail"""
        trackers = [
            'http://tracker1.example.com/announce',
            'http://tracker2.example.com/announce'
        ]
        
        with patch('bt.tracker.announce', side_effect=TrackerError("All failed")):
            with pytest.raises(TrackerError, match="All 2 trackers failed"):
                announce_with_fallback(
                    tracker_urls=trackers,
                    infohash=b'X' * 20,
                    peer_id=b'Y' * 20,
                    port=6881,
                    uploaded=0,
                    downloaded=0,
                    left=1000
                )
    
    def test_empty_tracker_list(self):
        """Test error with empty tracker list"""
        with pytest.raises(TrackerError, match="No tracker URLs provided"):
            announce_with_fallback(
                tracker_urls=[],
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
    
    def test_mixed_protocol_fallback(self):
        """Test fallback across different protocols"""
        trackers = [
            'udp://dead-tracker.example.com:6969',  # Will fail
            'http://working-tracker.example.com/announce'  # Will succeed
        ]
        
        expected_response = TrackerResponse(
            interval=1200,
            peers=[],
            complete=0,
            incomplete=0
        )
        
        call_count = [0]
        
        def mock_announce_func(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                raise TrackerError("UDP tracker failed")
            return expected_response
        
        with patch('bt.tracker.announce', side_effect=mock_announce_func):
            result, successful_url = announce_with_fallback(
                tracker_urls=trackers,
                infohash=b'X' * 20,
                peer_id=b'Y' * 20,
                port=6881,
                uploaded=0,
                downloaded=0,
                left=1000
            )
            
            assert successful_url == trackers[1]
            assert result == expected_response


class TestSimplifiedFallback:
    """Test simplified fallback interface"""
    
    def test_announce_simple_with_fallback(self):
        """Test simplified announce with fallback"""
        trackers = [
            'http://tracker1.example.com/announce',
            'http://tracker2.example.com/announce'
        ]
        
        expected_response = TrackerResponse(
            interval=1800,
            peers=[('192.168.1.1', 6881)],
            complete=100,
            incomplete=10
        )
        
        with patch('bt.tracker.announce_with_fallback') as mock_fallback:
            mock_fallback.return_value = (expected_response, trackers[0])
            
            result, url = announce_simple_with_fallback(
                tracker_urls=trackers,
                infohash=b'X' * 20,
                total_length=1000000
            )
            
            assert mock_fallback.called
            
            # Check that it was called with event='started'
            call_kwargs = mock_fallback.call_args[1]
            assert call_kwargs['event'] == 'started'
            assert call_kwargs['uploaded'] == 0
            assert call_kwargs['downloaded'] == 0
            assert call_kwargs['left'] == 1000000
    
    def test_peer_id_generation(self):
        """Test that peer_id is auto-generated if not provided"""
        trackers = ['http://tracker.example.com/announce']
        
        expected_response = TrackerResponse(
            interval=1800,
            peers=[],
            complete=0,
            incomplete=0
        )
        
        with patch('bt.tracker.announce_with_fallback') as mock_fallback:
            mock_fallback.return_value = (expected_response, trackers[0])
            
            announce_simple_with_fallback(
                tracker_urls=trackers,
                infohash=b'X' * 20,
                total_length=1000000
            )
            
            # Verify peer_id was generated (20 bytes)
            call_kwargs = mock_fallback.call_args[1]
            assert len(call_kwargs['peer_id']) == 20
