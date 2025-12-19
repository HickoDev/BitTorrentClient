#!/usr/bin/env python3
"""
Full torrent download with progress tracking.
Downloads all pieces from available peers.
Optimized with request pipelining and parallel peer connections.
"""

import sys
import time
import threading
from pathlib import Path
from typing import Set, Optional, Dict, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import deque

from bt.metainfo import parse_torrent_data
from bt.tracker import announce_simple_with_fallback, TrackerError
from bt.wire import (
    PeerConnection, MessageType,
    build_interested, build_request,
    parse_bitfield, parse_piece
)
from bt.pieces import PieceManager
from bt.storage import TorrentStorage
from bt.utils import generate_peer_id

# Performance tuning constants
PIPELINE_SIZE = 50# Number of block requests to pipeline
MAX_PARALLEL_PEERS = 10 # Number of peers to download from simultaneously
CONNECTION_TIMEOUT = 5.0  # Faster connection timeout


def download_from_peer(peer_ip: str, peer_port: int, meta, piece_manager, peer_id: bytes, 
                       peer_name: str, verbose: bool = False, lock: threading.Lock = None) -> int:
    """
    Download as many pieces as possible from a single peer with request pipelining.
    
    Optimizations:
    - Pipelines PIPELINE_SIZE block requests ahead for reduced latency
    - Thread-safe with lock for shared piece_manager access
    
    Returns:
        Number of pieces successfully downloaded
    """
    pieces_downloaded = 0
    
    try:
        if verbose:
            print(f"  Connecting to {peer_name}...")
        
        with PeerConnection(peer_ip, peer_port, timeout=CONNECTION_TIMEOUT) as conn:
            if verbose:
                print(f"  ✓ Connected")
            
            # Handshake
            conn.send_handshake(meta.infohash, peer_id)
            peer_handshake = conn.receive_handshake(meta.infohash)
            if verbose:
                print(f"  ✓ Handshake complete")
            
            # Get peer's bitfield
            first_msg = conn.receive_message()
            
            peer_has_pieces = set()
            already_unchoked = False
            
            if first_msg.message_id == MessageType.BITFIELD:
                bitfield_data = parse_bitfield(first_msg)
                peer_has_pieces = PieceManager.parse_peer_bitfield(
                    bitfield_data, 
                    len(meta.piece_hashes)
                )
                if verbose:
                    print(f"  ✓ Peer has {len(peer_has_pieces)} pieces")
            elif first_msg.message_id == MessageType.UNCHOKE:
                # No bitfield, assume peer has all pieces
                peer_has_pieces = set(range(len(meta.piece_hashes)))
                already_unchoked = True
                if verbose:
                    print(f"  ✓ Unchoked (no bitfield)")
            else:
                # No bitfield, assume peer has all pieces
                peer_has_pieces = set(range(len(meta.piece_hashes)))
                if verbose:
                    print(f"  ⚠ No bitfield, assuming all pieces")
            
            # Send interested
            conn.send_message(build_interested())
            if verbose:
                print(f"  ✓ Sent interested")
            
            # Wait for unchoke if needed
            if not already_unchoked:
                unchoked = False
                for _ in range(5):
                    msg = conn.receive_message()
                    if msg.message_id == MessageType.UNCHOKE:
                        unchoked = True
                        break
                
                if not unchoked:
                    if verbose:
                        print(f"  ✗ Peer didn't unchoke")
                    return 0
                elif verbose:
                    print(f"  ✓ Unchoked")
            
            # Download loop - keep downloading until we run out of pieces
            while True:
                # Find a piece we need that peer has (thread-safe)
                piece_to_download = None
                
                if lock:
                    lock.acquire()
                try:
                    for piece_idx in range(len(meta.piece_hashes)):
                        if not piece_manager.have_piece(piece_idx) and piece_idx in peer_has_pieces:
                            piece_to_download = piece_idx
                            break
                finally:
                    if lock:
                        lock.release()
                
                if piece_to_download is None:
                    # No more pieces to download from this peer
                    if verbose:
                        print(f"  ✓ No more pieces needed from this peer")
                    break
                
                # Download this piece with request pipelining
                if lock:
                    lock.acquire()
                try:
                    piece = piece_manager.get_piece(piece_to_download)
                finally:
                    if lock:
                        lock.release()
                
                # OPTIMIZATION: Request pipelining
                # Send PIPELINE_SIZE requests ahead instead of waiting for each block
                pending_blocks: deque[Tuple[int, int]] = deque()  # (begin, length) tuples
                blocks_to_request = list(piece.blocks)
                next_block_idx = 0
                blocks_received = 0
                total_blocks = len(blocks_to_request)
                
                # Send initial batch of requests
                initial_batch = min(PIPELINE_SIZE, total_blocks)
                for i in range(initial_batch):
                    block = blocks_to_request[i]
                    request_msg = build_request(
                        piece_index=piece_to_download,
                        begin=block.begin,
                        length=block.length
                    )
                    conn.send_message(request_msg)
                    pending_blocks.append((block.begin, block.length))
                    next_block_idx += 1
                
                # Receive blocks and send new requests to keep pipeline full
                timeout_count = 0
                piece_failed = False
                
                while blocks_received < total_blocks and not piece_failed:
                    try:
                        msg = conn.receive_message()
                        
                        if msg.message_id == MessageType.PIECE:
                            piece_idx, begin, block_data = parse_piece(msg)
                            
                            if piece_idx == piece_to_download:
                                # Remove from pending
                                try:
                                    pending_blocks.remove((begin, len(block_data)))
                                except ValueError:
                                    pass  # Block not in pending, might be duplicate
                                
                                # Add block to piece manager (thread-safe)
                                if lock:
                                    lock.acquire()
                                try:
                                    result = piece_manager.add_block(piece_idx, begin, block_data)
                                    blocks_received += 1
                                    
                                    if result is not None:
                                        # Piece complete!
                                        pieces_downloaded += 1
                                        completion = piece_manager.get_completion_percentage()
                                        stats = piece_manager.get_stats()
                                        
                                        print(f"✅ Piece {piece_to_download:4d} | {completion:6.2f}% | "
                                              f"{stats['complete']:4d}/{stats['total_pieces']:4d} | "
                                              f"From: {peer_name}")
                                finally:
                                    if lock:
                                        lock.release()
                                
                                # Send next request to keep pipeline full
                                if next_block_idx < total_blocks:
                                    block = blocks_to_request[next_block_idx]
                                    request_msg = build_request(
                                        piece_index=piece_to_download,
                                        begin=block.begin,
                                        length=block.length
                                    )
                                    conn.send_message(request_msg)
                                    pending_blocks.append((block.begin, block.length))
                                    next_block_idx += 1
                        
                        elif msg.message_id == MessageType.CHOKE:
                            # Peer choked us, stop downloading
                            if verbose:
                                print(f"  ✗ Peer choked us")
                            return pieces_downloaded
                        
                        elif msg.message_id is None:
                            # Keep-alive
                            timeout_count += 1
                            if timeout_count > 10:
                                if verbose:
                                    print(f"  ✗ Too many keep-alives")
                                piece_failed = True
                                break
                    
                    except Exception as e:
                        if verbose:
                            print(f"  ✗ Error receiving block: {e}")
                        piece_failed = True
                        break
                
                if piece_failed:
                    # Failed on this piece, try next piece
                    continue
                
    except Exception as e:
        if verbose:
            print(f"  ✗ Connection error: {e}")
    
    return pieces_downloaded


def download_torrent(torrent_path: str, output_dir: str = None) -> int:
    """
    Download entire torrent with progress tracking.
    
    Args:
        torrent_path: Path to .torrent file
        output_dir: Output directory (defaults to torrent name)
        
    Returns:
        0 on success, 1 on failure
    """
    print("=" * 70)
    print("BITTORRENT DOWNLOAD")
    print("=" * 70)
    print()
    
    # Parse torrent
    print(f"📁 Parsing: {torrent_path}")
    with open(torrent_path, 'rb') as f:
        torrent_data = f.read()
    
    meta = parse_torrent_data(torrent_data)
    print(f"✅ {meta.name}")
    print(f"   Size: {meta.total_length:,} bytes ({meta.total_length / (1024*1024):.1f} MB)")
    print(f"   Pieces: {len(meta.piece_hashes)}")
    print(f"   Infohash: {meta.infohash.hex()}")
    print()
    
    # Get peers
    print("📡 Contacting tracker...")
    trackers = []
    if meta.announce:
        trackers.append(meta.announce)
    if meta.announce_list:
        for tier in meta.announce_list:
            trackers.extend(tier)
    
    peer_id = generate_peer_id()
    
    try:
        response, working_url = announce_simple_with_fallback(
            tracker_urls=trackers,
            infohash=meta.infohash,
            total_length=meta.total_length,
            port=6881,
            peer_id=peer_id
        )
        print(f"✅ Got {len(response.peers)} peers")
        print()
    except TrackerError as e:
        print(f"❌ Failed: {e}")
        return 1
    
    if not response.peers:
        print("❌ No peers available")
        return 1
    
    # Setup storage
    if output_dir is None:
        output_dir = meta.name
    
    output_path = Path(output_dir).resolve()
    print(f"📂 Output: {output_path}")
    
    storage = TorrentStorage(meta.files, str(output_path), meta.piece_length)
    storage.preallocate()
    print(f"✅ Files preallocated")
    print()
    
    # Setup piece manager
    piece_manager = PieceManager(meta, storage)
    
    print("=" * 70)
    print("DOWNLOADING (Optimized: Pipelining + Parallel Peers)")
    print("=" * 70)
    print()
    
    # Download from peers with parallelization
    start_time = time.time()
    peer_lock = threading.Lock()  # Lock for thread-safe piece_manager access
    max_peers = len(response.peers)
    
    # OPTIMIZATION: Parallel peer connections
    # Use ThreadPoolExecutor to download from multiple peers simultaneously
    total_peers_used = 0
    
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_PEERS) as executor:
        # Submit download tasks for multiple peers
        futures = {}
        peers_to_try = min(MAX_PARALLEL_PEERS * 3, max_peers)  # Try 3x more peers than workers
        
        for peer_ip, peer_port in response.peers[:peers_to_try]:
            peer_name = f"{peer_ip}:{peer_port}"
            # Only verbose for first few peers
            verbose = (len(futures) < 3) or (max_peers == 1)
            
            future = executor.submit(
                download_from_peer,
                peer_ip, peer_port, meta, piece_manager, peer_id, peer_name, verbose, peer_lock
            )
            futures[future] = peer_name
            total_peers_used += 1
        
        # Wait for all downloads to complete
        for future in as_completed(futures):
            peer_name = futures[future]
            try:
                pieces_downloaded = future.result()
                # Check if download is complete
                if piece_manager.is_complete():
                    # Cancel remaining futures
                    for f in futures:
                        if not f.done():
                            f.cancel()
                    break
            except Exception as e:
                print(f"  ✗ Peer {peer_name} failed: {e}")
    
    elapsed = time.time() - start_time
    
    print()
    print("=" * 70)
    print("DOWNLOAD COMPLETE")
    print("=" * 70)
    
    stats = piece_manager.get_stats()
    completion = piece_manager.get_completion_percentage()
    
    print(f"Completion: {completion:.2f}%")
    print(f"Pieces: {stats['complete']}/{stats['total_pieces']}")
    print(f"Downloaded: {stats['complete'] * meta.piece_length:,} bytes")
    print(f"Time: {elapsed:.1f}s")
    if elapsed > 0:
        speed_kbps = (stats['complete'] * meta.piece_length / elapsed / 1024)
        print(f"Speed: {speed_kbps:.1f} KB/s ({speed_kbps / 1024:.2f} MB/s)")
    print(f"Peers used: {total_peers_used} (max {MAX_PARALLEL_PEERS} parallel)")
    print(f"Pipeline size: {PIPELINE_SIZE} requests")
    print()
    
    if completion == 100.0:
        print(f"✅ DOWNLOAD COMPLETE!")
        print(f"📁 Saved to: {output_path}")
        return 0
    else:
        print(f"⚠️  PARTIAL DOWNLOAD")
        print(f"📁 Partial files in: {output_path}")
        return 1


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python download_torrent.py <torrent_file> [output_dir]")
        print()
        print("Example:")
        print("  python download_torrent.py big-buck-bunny.torrent")
        print("  python download_torrent.py ubuntu.torrent ~/Downloads/ubuntu")
        print()
        sys.exit(1)
    
    torrent_path = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else None
    
    if not Path(torrent_path).exists():
        print(f"❌ File not found: {torrent_path}")
        sys.exit(1)
    
    sys.exit(download_torrent(torrent_path, output_dir))
