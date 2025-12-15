"""Unified tracker interface supporting both HTTP and UDP protocols.

This module provides a single interface for announcing to trackers,
automatically detecting and using the appropriate protocol.
"""

from typing import Optional, List

from .tracker_http import (
    TrackerResponse,
    TrackerError,
    announce as announce_http,
    generate_peer_id
)
from .tracker_udp import announce_udp


def announce(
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
    Announce to tracker (auto-detects HTTP vs UDP).
    
    This function automatically chooses the correct protocol based on
    the URL scheme:
    - http:// or https:// → HTTP tracker
    - udp:// → UDP tracker
    
    Args:
        announce_url: Tracker URL (http://, https://, or udp://)
        infohash: 20-byte torrent identifier
        peer_id: 20-byte client identifier
        port: Port we're listening on
        uploaded: Bytes uploaded
        downloaded: Bytes downloaded
        left: Bytes remaining
        event: Optional event ('started', 'completed', 'stopped')
        timeout: Request timeout in seconds
        
    Returns:
        TrackerResponse with peer list
        
    Raises:
        TrackerError: If announce fails or protocol is unsupported
    """
    if announce_url.startswith('http://') or announce_url.startswith('https://'):
        # HTTP/HTTPS tracker
        return announce_http(
            announce_url=announce_url,
            infohash=infohash,
            peer_id=peer_id,
            port=port,
            uploaded=uploaded,
            downloaded=downloaded,
            left=left,
            event=event,
            timeout=int(timeout)
        )
    elif announce_url.startswith('udp://'):
        # UDP tracker
        return announce_udp(
            announce_url=announce_url,
            infohash=infohash,
            peer_id=peer_id,
            port=port,
            uploaded=uploaded,
            downloaded=downloaded,
            left=left,
            event=event,
            timeout=timeout
        )
    else:
        raise TrackerError(f"Unsupported tracker protocol: {announce_url}")


def announce_with_fallback(
    tracker_urls: List[str],
    infohash: bytes,
    peer_id: bytes,
    port: int,
    uploaded: int,
    downloaded: int,
    left: int,
    event: Optional[str] = None,
    timeout: float = 15.0
) -> tuple[TrackerResponse, str]:
    """
    Try multiple trackers until one succeeds.
    
    This function attempts to announce to each tracker in the list
    until one responds successfully. This is useful when torrents
    have multiple trackers in their announce-list.
    
    Args:
        tracker_urls: List of tracker URLs to try
        infohash: 20-byte torrent identifier
        peer_id: 20-byte client identifier
        port: Port we're listening on
        uploaded: Bytes uploaded
        downloaded: Bytes downloaded
        left: Bytes remaining
        event: Optional event ('started', 'completed', 'stopped')
        timeout: Request timeout in seconds
        
    Returns:
        Tuple of (TrackerResponse, successful_url)
        
    Raises:
        TrackerError: If all trackers fail
    """
    if not tracker_urls:
        raise TrackerError("No tracker URLs provided")
    
    last_error = None
    
    for tracker_url in tracker_urls:
        try:
            response = announce(
                announce_url=tracker_url,
                infohash=infohash,
                peer_id=peer_id,
                port=port,
                uploaded=uploaded,
                downloaded=downloaded,
                left=left,
                event=event,
                timeout=timeout
            )
            # Success! Return response and the URL that worked
            return response, tracker_url
            
        except TrackerError as e:
            last_error = e
            continue  # Try next tracker
        except Exception as e:
            last_error = TrackerError(f"Unexpected error: {e}")
            continue
    
    # All trackers failed
    if last_error:
        raise TrackerError(f"All {len(tracker_urls)} trackers failed. Last error: {last_error}")
    else:
        raise TrackerError(f"All {len(tracker_urls)} trackers failed")


def announce_simple(
    announce_url: str,
    infohash: bytes,
    total_length: int,
    peer_id: Optional[bytes] = None,
    port: int = 6881
) -> TrackerResponse:
    """
    Simplified announce for initial peer discovery (auto-detects protocol).
    
    Args:
        announce_url: Tracker URL (http://, https://, or udp://)
        infohash: 20-byte torrent identifier
        total_length: Total torrent size in bytes
        peer_id: Optional peer ID (will generate if not provided)
        port: Port number to report
        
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


def announce_simple_with_fallback(
    tracker_urls: List[str],
    infohash: bytes,
    total_length: int,
    peer_id: Optional[bytes] = None,
    port: int = 6881
) -> tuple[TrackerResponse, str]:
    """
    Simplified announce with fallback for initial peer discovery.
    
    Tries multiple trackers until one succeeds.
    
    Args:
        tracker_urls: List of tracker URLs to try
        infohash: 20-byte torrent identifier
        total_length: Total torrent size in bytes
        peer_id: Optional peer ID (will generate if not provided)
        port: Port number to report
        
    Returns:
        Tuple of (TrackerResponse, successful_url)
        
    Raises:
        TrackerError: If all trackers fail
    """
    if peer_id is None:
        peer_id = generate_peer_id()
    
    return announce_with_fallback(
        tracker_urls=tracker_urls,
        infohash=infohash,
        peer_id=peer_id,
        port=port,
        uploaded=0,
        downloaded=0,
        left=total_length,
        event='started'
    )


__all__ = [
    'announce',
    'announce_with_fallback',
    'announce_simple',
    'announce_simple_with_fallback',
    'generate_peer_id',
    'TrackerResponse',
    'TrackerError'
]
