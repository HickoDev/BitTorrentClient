"""UDP tracker communication for BitTorrent.

This module implements the UDP tracker protocol (BEP 15).

UDP Protocol Flow:
1. CONNECT: Get a connection_id from tracker (valid for 60 seconds)
2. ANNOUNCE: Send announce with connection_id, get peer list
3. Re-connect if connection_id expires

All data is binary (struct.pack/unpack), not bencoded like HTTP.
"""

import random
import socket
import struct
import time
import urllib.parse
from typing import Optional

from .tracker_http import TrackerResponse, TrackerError, decode_compact_peers


# UDP Tracker Protocol Constants
PROTOCOL_ID = 0x41727101980  # Magic constant for connect request
ACTION_CONNECT = 0
ACTION_ANNOUNCE = 1
ACTION_SCRAPE = 2
ACTION_ERROR = 3

# Events
EVENT_NONE = 0
EVENT_COMPLETED = 1
EVENT_STARTED = 2
EVENT_STOPPED = 3


class UDPTracker:
    """
    UDP tracker client implementing BEP 15.
    
    The UDP tracker protocol is more efficient than HTTP:
    - Binary protocol (no HTTP overhead)
    - Single UDP packet for announce (vs full HTTP request)
    - Faster for trackers handling many requests
    
    Protocol:
    1. Connect: Send 16 bytes → Receive 16 bytes (get connection_id)
    2. Announce: Send 98 bytes → Receive 20 + 6N bytes (peers)
    
    Connection ID expires after 60 seconds and must be renewed.
    """
    
    def __init__(self, url: str, timeout: float = 15.0):
        """
        Initialize UDP tracker client.
        
        Args:
            url: UDP tracker URL (e.g., 'udp://tracker.example.com:6969')
            timeout: Socket timeout in seconds
        """
        self.url = url
        self.timeout = timeout
        self.connection_id: Optional[int] = None
        self.connection_expiry: float = 0
        
        # Parse URL to get host and port
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != 'udp':
            raise TrackerError(f"Not a UDP URL: {url}")
        
        self.host = parsed.hostname
        self.port = parsed.port or 80
        
        if not self.host:
            raise TrackerError(f"Invalid UDP tracker URL: {url}")
    
    def _create_socket(self) -> socket.socket:
        """
        Create and configure UDP socket.
        
        Returns:
            Configured UDP socket
        """
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(self.timeout)
        return sock
    
    def _generate_transaction_id(self) -> int:
        """
        Generate random 32-bit transaction ID.
        
        Transaction IDs are used to match requests with responses
        in case multiple requests are in flight.
        
        Returns:
            Random 32-bit unsigned integer
        """
        return random.randint(0, 2**32 - 1)
    
    def connect(self) -> None:
        """
        Perform UDP tracker connect handshake.
        
        Connect request (16 bytes):
        - Offset 0: protocol_id (8 bytes) = 0x41727101980
        - Offset 8: action (4 bytes) = 0 (connect)
        - Offset 12: transaction_id (4 bytes) = random
        
        Connect response (16 bytes):
        - Offset 0: action (4 bytes) = 0 (connect)
        - Offset 4: transaction_id (4 bytes) = matches request
        - Offset 8: connection_id (8 bytes) = used for future requests
        
        Raises:
            TrackerError: If connect fails
        """
        transaction_id = self._generate_transaction_id()
        
        # Build connect request (16 bytes)
        # Format: !QII = big-endian, unsigned long long (8), unsigned int (4), unsigned int (4)
        request = struct.pack('!QII', PROTOCOL_ID, ACTION_CONNECT, transaction_id)
        
        sock = self._create_socket()
        
        try:
            # Send connect request
            sock.sendto(request, (self.host, self.port))
            
            # Receive connect response (16 bytes expected)
            response, addr = sock.recvfrom(2048)
            
            if len(response) < 16:
                raise TrackerError(f"Invalid connect response length: {len(response)}")
            
            # Parse response
            # Format: !IIQ = big-endian, action (4), transaction_id (4), connection_id (8)
            action, resp_transaction_id, connection_id = struct.unpack('!IIQ', response[:16])
            
            # Validate response
            if action == ACTION_ERROR:
                # Error response format is different, message follows
                if len(response) > 8:
                    error_msg = response[8:].decode('utf-8', errors='replace')
                else:
                    error_msg = "Unknown error"
                raise TrackerError(f"Tracker returned error: {error_msg}")
            
            if action != ACTION_CONNECT:
                raise TrackerError(f"Invalid action in response: {action}")
            
            if resp_transaction_id != transaction_id:
                raise TrackerError(f"Transaction ID mismatch: {resp_transaction_id} != {transaction_id}")
            
            # Store connection_id with expiry time (60 seconds from now)
            self.connection_id = connection_id
            self.connection_expiry = time.time() + 60
            
        except socket.timeout:
            raise TrackerError(f"UDP tracker connect timeout after {self.timeout}s")
        except OSError as e:
            raise TrackerError(f"UDP socket error: {e}")
        finally:
            sock.close()
    
    def _ensure_connected(self) -> None:
        """
        Ensure we have a valid connection_id, reconnecting if needed.
        
        Connection IDs expire after 60 seconds, so we check the expiry
        time and reconnect if necessary.
        """
        if self.connection_id is None or time.time() >= self.connection_expiry:
            self.connect()
    
    def announce(
        self,
        infohash: bytes,
        peer_id: bytes,
        downloaded: int,
        uploaded: int,
        left: int,
        port: int = 6881,
        event: Optional[str] = None
    ) -> TrackerResponse:
        """
        Announce to UDP tracker and get peer list.
        
        Announce request (98 bytes):
        - Offset 0: connection_id (8 bytes)
        - Offset 8: action (4 bytes) = 1 (announce)
        - Offset 12: transaction_id (4 bytes) = random
        - Offset 16: info_hash (20 bytes)
        - Offset 36: peer_id (20 bytes)
        - Offset 56: downloaded (8 bytes)
        - Offset 64: left (8 bytes)
        - Offset 72: uploaded (8 bytes)
        - Offset 80: event (4 bytes) = 0: none, 1: completed, 2: started, 3: stopped
        - Offset 84: IP address (4 bytes) = 0 (default)
        - Offset 88: key (4 bytes) = random
        - Offset 92: num_want (4 bytes) = -1 (default)
        - Offset 96: port (2 bytes)
        
        Announce response (20 + 6N bytes):
        - Offset 0: action (4 bytes) = 1
        - Offset 4: transaction_id (4 bytes)
        - Offset 8: interval (4 bytes)
        - Offset 12: leechers (4 bytes)
        - Offset 16: seeders (4 bytes)
        - Offset 20: peers (6N bytes) = compact format
        
        Args:
            infohash: 20-byte torrent identifier
            peer_id: 20-byte client identifier
            downloaded: Bytes downloaded
            uploaded: Bytes uploaded
            left: Bytes remaining
            port: Port we're listening on
            event: Optional event string ('started', 'completed', 'stopped')
        
        Returns:
            TrackerResponse with peer list
            
        Raises:
            TrackerError: If announce fails
        """
        # Ensure we have valid connection
        self._ensure_connected()
        
        # Convert event string to integer
        event_value = EVENT_NONE
        if event == 'started':
            event_value = EVENT_STARTED
        elif event == 'completed':
            event_value = EVENT_COMPLETED
        elif event == 'stopped':
            event_value = EVENT_STOPPED
        
        transaction_id = self._generate_transaction_id()
        key = random.randint(0, 2**32 - 1)
        
        # Build announce request (98 bytes)
        # Format breakdown:
        # Q = connection_id (8)
        # I = action (4)
        # I = transaction_id (4)
        # 20s = info_hash (20)
        # 20s = peer_id (20)
        # Q = downloaded (8)
        # Q = left (8)
        # Q = uploaded (8)
        # I = event (4)
        # I = IP (4)
        # I = key (4)
        # i = num_want (4, signed)
        # H = port (2)
        request = struct.pack(
            '!QII20s20sQQQIIIiH',
            self.connection_id,
            ACTION_ANNOUNCE,
            transaction_id,
            infohash,
            peer_id,
            downloaded,
            left,
            uploaded,
            event_value,
            0,           # IP address (0 = default)
            key,
            -1,          # num_want (-1 = default)
            port
        )
        
        assert len(request) == 98, f"Announce request must be 98 bytes, got {len(request)}"
        
        sock = self._create_socket()
        
        try:
            # Send announce request
            sock.sendto(request, (self.host, self.port))
            
            # Receive announce response
            response, addr = sock.recvfrom(65536)  # Large buffer for many peers
            
            if len(response) < 20:
                raise TrackerError(f"Invalid announce response length: {len(response)}")
            
            # Parse response header (20 bytes)
            action, resp_transaction_id, interval, leechers, seeders = struct.unpack(
                '!IIIII',
                response[:20]
            )
            
            # Check for error response
            if action == ACTION_ERROR:
                if len(response) > 8:
                    error_msg = response[8:].decode('utf-8', errors='replace')
                else:
                    error_msg = "Unknown error"
                raise TrackerError(f"Tracker returned error: {error_msg}")
            
            if action != ACTION_ANNOUNCE:
                raise TrackerError(f"Invalid action in response: {action}")
            
            if resp_transaction_id != transaction_id:
                raise TrackerError(f"Transaction ID mismatch: {resp_transaction_id} != {transaction_id}")
            
            # Parse peers (compact format, 6 bytes each)
            peers_data = response[20:]
            peers = decode_compact_peers(peers_data)
            
            return TrackerResponse(
                interval=interval,
                peers=peers,
                complete=seeders,      # UDP calls them 'seeders'
                incomplete=leechers,   # UDP calls them 'leechers'
                tracker_id=None        # UDP doesn't use tracker_id
            )
            
        except socket.timeout:
            raise TrackerError(f"UDP tracker announce timeout after {self.timeout}s")
        except OSError as e:
            raise TrackerError(f"UDP socket error: {e}")
        finally:
            sock.close()


def announce_udp(
    announce_url: str,
    infohash: bytes,
    peer_id: bytes,
    port: int,
    uploaded: int,
    downloaded: int,
    left: int,
    event: Optional[str] = None,
    timeout: float = 15.0
) -> TrackerResponse:
    """
    Announce to UDP tracker (convenience function).
    
    This is the UDP equivalent of announce() in tracker_http.py.
    
    Args:
        announce_url: UDP tracker URL
        infohash: 20-byte torrent identifier
        peer_id: 20-byte client identifier
        port: Port we're listening on
        uploaded: Bytes uploaded
        downloaded: Bytes downloaded
        left: Bytes remaining
        event: Optional event ('started', 'completed', 'stopped')
        timeout: Socket timeout in seconds
        
    Returns:
        TrackerResponse with peer list
        
    Raises:
        TrackerError: If announce fails
    """
    tracker = UDPTracker(announce_url, timeout=timeout)
    return tracker.announce(
        infohash=infohash,
        peer_id=peer_id,
        downloaded=downloaded,
        uploaded=uploaded,
        left=left,
        port=port,
        event=event
    )
