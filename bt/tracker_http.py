"""HTTP tracker communication for BitTorrent.

This module handles announcing to HTTP trackers and parsing peer lists.

Tracker Protocol Flow:
1. Client builds announce URL with parameters (infohash, peer_id, stats)
2. Client sends HTTP GET request to tracker
3. Tracker responds with bencoded dictionary containing peer list
4. Client parses compact peers (6 bytes per peer: 4 IP + 2 port)
"""

import random
import struct
import urllib.parse
from dataclasses import dataclass
from typing import Optional

try:
    import requests
except ImportError:
    requests = None

from .bencode import bdecode, BencodeError


class TrackerError(Exception):
    """Raised when tracker communication fails"""
    pass


@dataclass
class TrackerResponse:
    """Parsed tracker announce response"""
    interval: int                      # Seconds until next announce
    peers: list[tuple[str, int]]       # List of (ip_address, port)
    complete: Optional[int] = None     # Number of seeders (peers with complete file)
    incomplete: Optional[int] = None   # Number of leechers (peers downloading)
    tracker_id: Optional[bytes] = None # Tracker ID for future announces


def generate_peer_id() -> bytes:
    """
    Generate a 20-byte peer ID to identify this client.
    
    Format: -PC0001-XXXXXXXXXXXX
    - PC = client code (Python Client)
    - 0001 = version
    - XXXXXXXXXXXX = 12 random digits
    
    The peer ID identifies us to other peers and the tracker.
    Different clients use different formats (e.g., -AZ2060- for Azureus).
    
    Returns:
        20-byte peer ID
    """
    prefix = b'-PC0001-'  # 8 bytes
    random_part = ''.join(str(random.randint(0, 9)) for _ in range(12))
    peer_id = prefix + random_part.encode('ascii')
    
    assert len(peer_id) == 20, "Peer ID must be exactly 20 bytes"
    return peer_id


def urlencode_binary(data: bytes) -> str:
    """
    URL-encode binary data (like infohash) for tracker announce.
    
    The infohash is raw 20 bytes (not hex!). We need to URL-encode it
    because it contains arbitrary bytes that aren't valid in URLs.
    
    Example:
        Input:  b'\\x12\\x34\\x56'
        Output: '%12%34%56'
    
    Python's urllib.parse.quote_from_bytes does this correctly,
    encoding each byte as %XX.
    
    Args:
        data: Binary data to encode
        
    Returns:
        URL-encoded string
    """
    # safe='' means encode ALL bytes (including slashes, etc.)
    return urllib.parse.quote_from_bytes(data, safe='')


def decode_compact_peers(peers_bytes: bytes) -> list[tuple[str, int]]:
    """
    Decode compact peer format into list of (IP, port) tuples.
    
    Compact format (RFC standard):
    - Each peer is exactly 6 bytes
    - Bytes 0-3: IPv4 address (4 bytes, big-endian)
    - Bytes 4-5: Port (2 bytes, big-endian, unsigned)
    
    Example: b'\\xc0\\xa8\\x01\\x64\\x1a\\xe1'
    - IP bytes: c0.a8.01.64 = 192.168.1.100
    - Port bytes: 1a.e1 = 6881 (in decimal)
    
    Big-endian means most significant byte first (network byte order).
    
    Args:
        peers_bytes: Raw bytes from tracker response
        
    Returns:
        List of (ip_address, port) tuples
        
    Raises:
        TrackerError: If data length is not multiple of 6
    """
    if len(peers_bytes) % 6 != 0:
        raise TrackerError(f"Invalid compact peers length: {len(peers_bytes)} (must be multiple of 6)")
    
    peers = []
    
    # Process in chunks of 6 bytes
    for i in range(0, len(peers_bytes), 6):
        # Extract 6-byte chunk for this peer
        peer_data = peers_bytes[i:i+6]
        
        # Unpack IP address (4 bytes)
        # '!I' = network byte order (big-endian), unsigned int (4 bytes)
        ip_int, = struct.unpack('!I', peer_data[0:4])
        
        # Convert IP integer to dotted decimal notation
        # Example: 3232235876 -> "192.168.1.100"
        ip_address = '.'.join([
            str((ip_int >> 24) & 0xFF),  # Most significant byte
            str((ip_int >> 16) & 0xFF),
            str((ip_int >> 8) & 0xFF),
            str(ip_int & 0xFF)            # Least significant byte
        ])
        
        # Unpack port (2 bytes)
        # '!H' = network byte order, unsigned short (2 bytes)
        port, = struct.unpack('!H', peer_data[4:6])
        
        peers.append((ip_address, port))
    
    return peers


def parse_tracker_response(response_data: bytes) -> TrackerResponse:
    """
    Parse bencoded tracker response.
    
    Expected format:
    {
        b'interval': <int>,       # Required: seconds until next announce
        b'peers': <bytes>,        # Required: compact peer list (6N bytes)
        b'complete': <int>,       # Optional: number of seeders
        b'incomplete': <int>,     # Optional: number of leechers
        b'tracker id': <bytes>,   # Optional: ID to use in future announces
        b'failure reason': <str>  # If present, announce failed
    }
    
    Args:
        response_data: Raw bencoded bytes from tracker
        
    Returns:
        TrackerResponse object
        
    Raises:
        TrackerError: If response is malformed or indicates failure
    """
    try:
        response = bdecode(response_data)
    except BencodeError as e:
        raise TrackerError(f"Failed to decode tracker response: {e}")
    
    if not isinstance(response, dict):
        raise TrackerError("Tracker response must be a dictionary")
    
    # Check for failure
    if b'failure reason' in response:
        reason = response[b'failure reason']
        if isinstance(reason, bytes):
            reason = reason.decode('utf-8', errors='replace')
        raise TrackerError(f"Tracker returned failure: {reason}")
    
    # Extract required fields
    if b'interval' not in response:
        raise TrackerError("Missing 'interval' in tracker response")
    
    interval = response[b'interval']
    if not isinstance(interval, int):
        raise TrackerError("'interval' must be an integer")
    
    if interval <= 0:
        raise TrackerError(f"Invalid interval: {interval}")
    
    # Parse peers
    if b'peers' not in response:
        raise TrackerError("Missing 'peers' in tracker response")
    
    peers_data = response[b'peers']
    
    # Peers can be in two formats:
    # 1. Compact: bytes (6 per peer)
    # 2. Dictionary list: [{'peer id': ..., 'ip': ..., 'port': ...}, ...]
    # We only support compact for now (it's standard and more efficient)
    
    if isinstance(peers_data, bytes):
        peers = decode_compact_peers(peers_data)
    elif isinstance(peers_data, list):
        # Dictionary format (non-compact, legacy)
        peers = []
        for peer_dict in peers_data:
            if not isinstance(peer_dict, dict):
                continue
            if b'ip' in peer_dict and b'port' in peer_dict:
                ip = peer_dict[b'ip']
                port = peer_dict[b'port']
                if isinstance(ip, bytes):
                    ip = ip.decode('ascii', errors='ignore')
                if isinstance(port, int):
                    peers.append((ip, port))
    else:
        raise TrackerError("'peers' must be bytes (compact) or list")
    
    # Extract optional fields
    complete = response.get(b'complete')
    if complete is not None and not isinstance(complete, int):
        complete = None
    
    incomplete = response.get(b'incomplete')
    if incomplete is not None and not isinstance(incomplete, int):
        incomplete = None
    
    tracker_id = response.get(b'tracker id')
    if tracker_id is not None and not isinstance(tracker_id, bytes):
        tracker_id = None
    
    return TrackerResponse(
        interval=interval,
        peers=peers,
        complete=complete,
        incomplete=incomplete,
        tracker_id=tracker_id
    )


def announce(
    announce_url: str,
    infohash: bytes,
    peer_id: bytes,
    port: int,
    uploaded: int,
    downloaded: int,
    left: int,
    event: Optional[str] = None,
    tracker_id: Optional[bytes] = None,
    timeout: int = 10
) -> TrackerResponse:
    """
    Announce to HTTP tracker and get peer list.
    
    This is the main function for tracker communication. It:
    1. Builds the announce URL with all required parameters
    2. Sends HTTP GET request
    3. Parses the bencoded response
    4. Returns structured peer list
    
    Args:
        announce_url: Tracker URL (e.g., 'http://tracker.example.com:6969/announce')
        infohash: 20-byte SHA-1 hash identifying the torrent
        peer_id: 20-byte ID identifying this client
        port: TCP port we're listening on (0-65535, use 6881 if not listening)
        uploaded: Total bytes uploaded so far
        downloaded: Total bytes downloaded so far
        left: Bytes remaining to download (0 = complete)
        event: Optional event: 'started', 'completed', or 'stopped'
        tracker_id: Optional tracker ID from previous announce
        timeout: HTTP request timeout in seconds
        
    Returns:
        TrackerResponse with peer list and metadata
        
    Raises:
        TrackerError: If announce fails or response is invalid
    """
    if requests is None:
        raise TrackerError("requests library not available. Install with: pip install requests")
    
    # Validate inputs
    if len(infohash) != 20:
        raise TrackerError(f"infohash must be 20 bytes, got {len(infohash)}")
    
    if len(peer_id) != 20:
        raise TrackerError(f"peer_id must be 20 bytes, got {len(peer_id)}")
    
    if not (0 <= port <= 65535):
        raise TrackerError(f"Invalid port: {port}")
    
    if event and event not in ['started', 'completed', 'stopped']:
        raise TrackerError(f"Invalid event: {event}")
    
    # Build query parameters
    # Note: We manually construct the URL to control binary encoding
    params = {
        'info_hash': urlencode_binary(infohash),
        'peer_id': urlencode_binary(peer_id),
        'port': str(port),
        'uploaded': str(uploaded),
        'downloaded': str(downloaded),
        'left': str(left),
        'compact': '1',  # Request compact peer format
    }
    
    if event:
        params['event'] = event
    
    if tracker_id:
        params['trackerid'] = urlencode_binary(tracker_id)
    
    # Build full URL
    # We manually construct query string to ensure proper encoding
    query_parts = []
    for key, value in params.items():
        # Keys are already strings, values too
        query_parts.append(f"{key}={value}")
    
    query_string = '&'.join(query_parts)
    
    # Combine base URL with query string
    separator = '&' if '?' in announce_url else '?'
    full_url = f"{announce_url}{separator}{query_string}"
    
    # Make HTTP request
    try:
        response = requests.get(full_url, timeout=timeout)
        response.raise_for_status()  # Raise exception for 4xx/5xx status codes
    except requests.exceptions.Timeout:
        raise TrackerError(f"Tracker request timed out after {timeout}s")
    except requests.exceptions.RequestException as e:
        raise TrackerError(f"HTTP request failed: {e}")
    
    # Parse response
    return parse_tracker_response(response.content)


def announce_simple(
    announce_url: str,
    infohash: bytes,
    total_length: int,
    peer_id: Optional[bytes] = None,
    port: int = 6881
) -> TrackerResponse:
    """
    Simplified announce for initial peer discovery.
    
    This is a convenience wrapper around announce() for the common case
    of just starting a download and getting an initial peer list.
    
    Args:
        announce_url: Tracker URL
        infohash: 20-byte torrent identifier
        total_length: Total torrent size in bytes
        peer_id: Optional peer ID (will generate if not provided)
        port: Port number to report (default: 6881)
        
    Returns:
        TrackerResponse with peer list
    """
    if peer_id is None:
        peer_id = generate_peer_id()
    
    return announce(
        announce_url=announce_url,
        infohash=infohash,
        peer_id=peer_id,
        port=port,
        uploaded=0,
        downloaded=0,
        left=total_length,
        event='started'
    )
