"""Test downloading a single piece from a real torrent.

This demonstrates the full download pipeline:
- Parse torrent
- Get peers from tracker
- Connect to peer and handshake
- Setup piece manager
- Request blocks
- Assemble and verify piece

Usage:
    python test_download_piece.py path/to/file.torrent
"""

import sys
from pathlib import Path
import tempfile
import shutil

from bt.metainfo import parse_torrent, format_infohash
from bt.tracker import announce_simple_with_fallback, TrackerError
from bt.tracker_http import generate_peer_id
from bt.wire import (
    PeerConnection, 
    MessageType,
    build_interested,
    build_request,
    parse_bitfield,
    parse_piece
)
from bt.storage import TorrentStorage
from bt.pieces import PieceManager


def test_download_piece(torrent_path: str):
    """
    Test downloading a single piece from a real torrent.
    
    This demonstrates the complete download pipeline.
    """
    print("=" * 70)
    print("DOWNLOAD PIECE TEST")
    print("=" * 70)
    print()
    
    # Step 1: Parse torrent
    print(f"📁 Parsing torrent file: {torrent_path}")
    try:
        meta = parse_torrent(torrent_path)
    except Exception as e:
        print(f"❌ Failed to parse torrent: {e}")
        return 1
    
    print(f"✅ Torrent parsed")
    print(f"   Name: {meta.name}")
    print(f"   Infohash: {format_infohash(meta.infohash)}")
    print(f"   Total size: {meta.total_length:,} bytes")
    print(f"   Pieces: {len(meta.piece_hashes)}")
    print(f"   Piece size: {meta.piece_length:,} bytes")
    print()
    
    # Step 2: Get peers from tracker
    print("📡 Getting peers from tracker...")
    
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
        print(f"✅ Got {len(response.peers)} peers from {working_url}")
    except TrackerError as e:
        print(f"❌ Failed to get peers: {e}")
        return 1
    
    if not response.peers:
        print("❌ No peers available")
        return 1
    
    print()
    
    # Step 3: Setup storage (in temp directory)
    temp_dir = tempfile.mkdtemp(prefix="bittorrent_test_")
    print(f"📂 Created temporary storage: {temp_dir}")
    
    try:
        storage = TorrentStorage(meta.files, temp_dir, meta.piece_length)
        print(f"✅ Storage initialized")
        print()
        
        # Step 4: Setup piece manager
        piece_manager = PieceManager(meta, storage)
        print(f"📊 Piece manager initialized")
        print(f"   Total pieces: {len(piece_manager.pieces)}")
        print()
        
        # Step 5: Try to download first piece from a peer
        print("🔍 Attempting to download first piece...")
        print()
        
        max_peer_attempts = min(10, len(response.peers))
        success = False
        
        for attempt, (peer_ip, peer_port) in enumerate(response.peers[:max_peer_attempts], 1):
            print(f"[{attempt}/{max_peer_attempts}] Trying peer {peer_ip}:{peer_port}")
            
            try:
                # Connect to peer
                with PeerConnection(peer_ip, peer_port, timeout=10.0) as conn:
                    print(f"   🔌 Connected")
                    
                    # Handshake
                    conn.send_handshake(meta.infohash, peer_id)
                    peer_handshake = conn.receive_handshake(meta.infohash)
                    print(f"   🤝 Handshake complete")
                    
                    # Get peer's bitfield
                    first_msg = conn.receive_message()
                    
                    peer_has_pieces = set()
                    if first_msg.message_id == MessageType.BITFIELD:
                        bitfield_data = parse_bitfield(first_msg)
                        peer_has_pieces = PieceManager.parse_peer_bitfield(
                            bitfield_data, 
                            len(meta.piece_hashes)
                        )
                        print(f"   📊 Peer has {len(peer_has_pieces)} pieces")
                    
                    # Check if peer has first piece
                    if 0 not in peer_has_pieces:
                        print(f"   ⚠️  Peer doesn't have piece 0, skipping")
                        print()
                        continue
                    
                    # Send interested
                    conn.send_message(build_interested())
                    print(f"   💌 Sent interested")
                    
                    # Wait for unchoke (with timeout)
                    unchoked = False
                    for _ in range(5):  # Try up to 5 messages
                        msg = conn.receive_message()
                        if msg.message_id == MessageType.UNCHOKE:
                            unchoked = True
                            print(f"   🔓 Peer unchoked us!")
                            break
                    
                    if not unchoked:
                        print(f"   ⚠️  Peer didn't unchoke us, trying next peer")
                        print()
                        continue
                    
                    # Request blocks for piece 0
                    piece = piece_manager.get_piece(0)
                    print(f"   📦 Requesting {len(piece.blocks)} blocks for piece 0...")
                    
                    blocks_received = 0
                    for block in piece.blocks:
                        # Send request
                        request_msg = build_request(
                            piece_index=0,
                            begin=block.begin,
                            length=block.length
                        )
                        conn.send_message(request_msg)
                        
                        # Wait for piece message (or other messages)
                        while True:
                            msg = conn.receive_message()
                            
                            if msg.message_id == MessageType.PIECE:
                                piece_idx, begin, block_data = parse_piece(msg)
                                
                                if piece_idx == 0:
                                    # Add block to piece manager
                                    result = piece_manager.add_block(piece_idx, begin, block_data)
                                    blocks_received += 1
                                    print(f"      Block {blocks_received}/{len(piece.blocks)} received", end='\r')
                                    
                                    if result is not None:
                                        # Piece complete and verified!
                                        print()
                                        print(f"   ✅ PIECE 0 COMPLETE AND VERIFIED!")
                                        success = True
                                        break
                                    
                                    break  # Go to next block request
                            
                            elif msg.message_id == MessageType.CHOKE:
                                print()
                                print(f"   ⚠️  Peer choked us")
                                break
                        
                        if success:
                            break
                    
                    if success:
                        print()
                        print(f"🎉 Successfully downloaded and verified piece 0!")
                        print()
                        break
                    else:
                        print()
                        print(f"   ⚠️  Failed to complete piece 0")
                        print()
                    
            except Exception as e:
                print(f"   ❌ Error: {e}")
                print()
                continue
        
        if success:
            # Show stats
            stats = piece_manager.get_stats()
            completion = piece_manager.get_completion_percentage()
            
            print("=" * 70)
            print("DOWNLOAD STATISTICS")
            print("=" * 70)
            print(f"Completion: {completion:.2f}%")
            print(f"Complete pieces: {stats['complete']}/{stats['total_pieces']}")
            print(f"Piece 0 location: {temp_dir}")
            print()
            print("✅ DOWNLOAD PIPELINE WORKING!")
            print()
            print("What worked:")
            print("  ✅ Parsed .torrent file")
            print("  ✅ Got peers from tracker")
            print("  ✅ Connected to peer via TCP")
            print("  ✅ Exchanged handshake")
            print("  ✅ Received bitfield")
            print("  ✅ Got unchoked")
            print("  ✅ Requested blocks")
            print("  ✅ Received piece data")
            print("  ✅ Verified SHA-1 hash")
            print("  ✅ Wrote to storage")
            print()
            print("Next steps:")
            print("  - Download remaining pieces")
            print("  - Handle multiple peers simultaneously")
            print("  - Implement piece selection strategy")
            print("  - Add progress tracking")
            
            return 0
        else:
            print("=" * 70)
            print("❌ FAILED TO DOWNLOAD PIECE")
            print("=" * 70)
            print()
            print("Possible reasons:")
            print("  - No peers were willing to unchoke us")
            print("  - Network timeout")
            print("  - Peers disconnected")
            print()
            print("Try:")
            print("  - Using a popular torrent (Ubuntu, Debian)")
            print("  - Running test multiple times")
            return 1
    
    finally:
        # Cleanup
        print()
        print(f"🗑️  Cleaning up temporary directory...")
        shutil.rmtree(temp_dir, ignore_errors=True)
        print(f"✅ Cleanup complete")


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python test_download_piece.py <torrent_file>")
        print()
        print("Example:")
        print("  python test_download_piece.py ubuntu-22.04.torrent")
        print()
        print("This will:")
        print("  1. Parse the torrent file")
        print("  2. Contact tracker to get peers")
        print("  3. Connect to a peer")
        print("  4. Request and download the first piece")
        print("  5. Verify the piece hash")
        print("  6. Write to temporary storage")
        print()
        print("Legal torrents:")
        print("  - Ubuntu: https://ubuntu.com/download/alternative-downloads")
        print("  - Debian: https://www.debian.org/CD/torrent-cd/")
        sys.exit(1)
    
    torrent_path = sys.argv[1]
    
    if not Path(torrent_path).exists():
        print(f"❌ File not found: {torrent_path}")
        sys.exit(1)
    
    sys.exit(test_download_piece(torrent_path))
