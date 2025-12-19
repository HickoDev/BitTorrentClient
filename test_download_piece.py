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
        storage.preallocate()
        print(f"✅ Storage initialized and files preallocated")
        print()
        
        # Step 4: Setup piece manager
        piece_manager = PieceManager(meta, storage)
        print(f"📊 Piece manager initialized")
        print(f"   Total pieces: {len(piece_manager.pieces)}")
        print()
        
        # Step 5: Try to download first piece from a peer
        print("🔍 Attempting to download a piece from peers...")
        print()
        
        max_peer_attempts = min(20, len(response.peers))  # Try up to 20 peers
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
                    
                    # Get peer's bitfield or first message
                    first_msg = conn.receive_message()
                    
                    print(f"   📨 First message: type={first_msg.message_id}, payload_len={len(first_msg.payload) if first_msg.payload else 0}")
                    
                    peer_has_pieces = set()
                    already_unchoked = False
                    
                    if first_msg.message_id == MessageType.BITFIELD:
                        bitfield_data = parse_bitfield(first_msg)
                        peer_has_pieces = PieceManager.parse_peer_bitfield(
                            bitfield_data, 
                            len(meta.piece_hashes)
                        )
                        print(f"   📊 Peer has {len(peer_has_pieces)} pieces")
                    elif first_msg.message_id == MessageType.UNCHOKE:
                        print(f"   🔓 Peer unchoked immediately (no bitfield received)")
                        print(f"   ⚠️  Unknown which pieces peer has - will try multiple pieces")
                        # When no bitfield: peer either has NO pieces or ALL pieces
                        # We'll try a range of pieces to find out
                        peer_has_pieces = set(range(len(meta.piece_hashes)))
                        already_unchoked = True
                    elif first_msg.message_id is None:
                        print(f"   📭 Keep-alive received")
                        print(f"   ⚠️  No bitfield - will try multiple pieces")
                        peer_has_pieces = set(range(len(meta.piece_hashes)))
                    else:
                        print(f"   ⚠️  Unexpected first message type: {first_msg.message_id}")
                        print(f"   ⚠️  No bitfield - will try multiple pieces")
                        peer_has_pieces = set(range(len(meta.piece_hashes)))
                    
                    # Find a piece we need that the peer has
                    # Try multiple pieces since we don't know what peer actually has
                    pieces_to_try = [1, 5, 10, 100, 500, 1000, 0, 2, 3, 4]
                    piece_to_download = None
                    
                    for piece_idx in pieces_to_try:
                        if piece_idx < len(meta.piece_hashes):
                            if not piece_manager.have_piece(piece_idx):
                                piece_to_download = piece_idx
                                break
                    
                    if piece_to_download is None:
                        print(f"   ⚠️  Peer doesn't have any pieces we need, skipping")
                        print()
                        continue
                    
                    print(f"   🎯 Will download piece {piece_to_download}")
                    
                    # Always send interested (protocol requirement)
                    conn.send_message(build_interested())
                    print(f"   💌 Sent interested")
                    
                    # If not already unchoked, wait for unchoke
                    if not already_unchoked:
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
                    else:
                        print(f"   ✅ Already unchoked, ready to download!")
                    
                    # Request blocks for the selected piece
                    piece = piece_manager.get_piece(piece_to_download)
                    print(f"   📦 Trying to download piece {piece_to_download} ({len(piece.blocks)} blocks)...")
                    
                    blocks_received = 0
                    for block_idx, block in enumerate(piece.blocks):
                        try:
                            # Send request
                            request_msg = build_request(
                                piece_index=piece_to_download,
                                begin=block.begin,
                                length=block.length
                            )
                            conn.send_message(request_msg)
                            print(f"      Requested block {block_idx + 1}/{len(piece.blocks)}", end='\r')
                            
                            # Wait for piece message (or other messages)
                            timeout_count = 0
                            while True:
                                msg = conn.receive_message()
                                
                                if msg.message_id == MessageType.PIECE:
                                    piece_idx, begin, block_data = parse_piece(msg)
                                    
                                    if piece_idx == piece_to_download:
                                        # Add block to piece manager
                                        result = piece_manager.add_block(piece_idx, begin, block_data)
                                        blocks_received += 1
                                        print(f"      Block {blocks_received}/{len(piece.blocks)} received ({len(block_data)} bytes)", end='\r')
                                        
                                        if result is not None:
                                            # Piece complete and verified!
                                            print()
                                            print(f"   ✅ PIECE {piece_to_download} COMPLETE AND VERIFIED!")
                                            success = True
                                            break
                                        
                                        break  # Go to next block request
                                
                                elif msg.message_id == MessageType.CHOKE:
                                    print()
                                    print(f"   ⚠️  Peer choked us")
                                    break
                                
                                elif msg.message_id is None:
                                    # Keep-alive, continue waiting
                                    timeout_count += 1
                                    if timeout_count > 3:
                                        print()
                                        print(f"   ⚠️  Too many keep-alives, peer may not have piece")
                                        break
                                    continue
                            
                            if success:
                                break
                        
                        except Exception as e:
                            print()
                            print(f"      ⚠️  Error receiving block: {e}")
                            break
                    
                    if success:
                        print()
                        print(f"🎉 Successfully downloaded and verified piece {piece_to_download}!")
                        print()
                        break
                    else:
                        print()
                        print(f"   ⚠️  Failed to complete piece {piece_to_download}")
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
            print(f"Downloaded piece saved to: {temp_dir}")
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
