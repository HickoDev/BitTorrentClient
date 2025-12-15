"""Test peer wire protocol with a real torrent file.

Usage:
    python test_real_peer.py path/to/file.torrent
"""

import sys
from pathlib import Path

from bt.metainfo import parse_torrent, format_infohash
from bt.tracker import announce_simple_with_fallback, TrackerError
from bt.tracker_http import generate_peer_id
from bt.wire import PeerConnection, build_interested, build_unchoke, MessageType, parse_bitfield


def test_peer_wire(torrent_path: str):
    """
    Test peer wire protocol with a real torrent file.
    
    This will:
    1. Parse the .torrent file
    2. Announce to trackers to get peers
    3. Connect to a peer and perform handshake
    4. Exchange basic messages
    """
    print("=" * 70)
    print("PEER WIRE PROTOCOL TEST")
    print("=" * 70)
    print()
    
    # Step 1: Parse torrent file
    print(f"📁 Parsing torrent file: {torrent_path}")
    try:
        meta = parse_torrent(torrent_path)
    except Exception as e:
        print(f"❌ Failed to parse torrent: {e}")
        return 1
    
    print(f"✅ Torrent parsed successfully")
    print(f"   Name: {meta.name}")
    print(f"   Infohash: {format_infohash(meta.infohash)}")
    print(f"   Total size: {meta.total_length:,} bytes")
    print(f"   Pieces: {len(meta.piece_hashes)}")
    print()
    
    # Step 2: Get peers from tracker
    print("📡 Announcing to tracker to get peer list...")
    
    # Collect trackers
    trackers = []
    if meta.announce:
        trackers.append(meta.announce)
    if meta.announce_list:
        for tier in meta.announce_list:
            trackers.extend(tier)
    
    if not trackers:
        print("❌ No trackers found in torrent")
        return 1
    
    # Generate peer ID
    peer_id = generate_peer_id()
    
    try:
        response, working_url = announce_simple_with_fallback(
            tracker_urls=trackers,
            infohash=meta.infohash,
            total_length=meta.total_length,
            port=6881,
            peer_id=peer_id
        )
        print(f"✅ Connected to tracker: {working_url}")
        print(f"   Peers found: {len(response.peers)}")
    except TrackerError as e:
        print(f"❌ Failed to get peers: {e}")
        return 1
    
    if not response.peers:
        print("❌ No peers available to connect to")
        return 1
    
    print()
    
    # Step 3: Try connecting to peers
    print(f"👥 Attempting to connect to peers...")
    print()
    
    max_attempts = min(5, len(response.peers))
    successful_handshakes = 0
    
    for i, (peer_ip, peer_port) in enumerate(response.peers[:max_attempts], 1):
        print(f"[{i}/{max_attempts}] Connecting to {peer_ip}:{peer_port}")
        
        try:
            # Create connection
            conn = PeerConnection(peer_ip, peer_port, timeout=5.0)
            
            # Connect
            print(f"   🔌 Establishing TCP connection...")
            conn.connect()
            print(f"   ✅ TCP connection established")
            
            # Send handshake
            print(f"   🤝 Sending handshake...")
            conn.send_handshake(infohash=meta.infohash, peer_id=peer_id)
            print(f"   ✅ Handshake sent")
            
            # Receive handshake
            print(f"   🤝 Waiting for peer handshake...")
            peer_handshake = conn.receive_handshake(expected_infohash=meta.infohash)
            print(f"   ✅ Handshake received!")
            print(f"      Peer ID: {peer_handshake.peer_id[:8].hex()}...")
            
            successful_handshakes += 1
            
            # Try to receive first message (usually bitfield)
            print(f"   📨 Waiting for first message...")
            try:
                first_msg = conn.receive_message()
                
                if first_msg.message_id is None:
                    print(f"   📭 Received: keep-alive")
                elif first_msg.message_id == MessageType.BITFIELD:
                    bitfield_data = parse_bitfield(first_msg)
                    print(f"   📊 Received: bitfield ({len(bitfield_data)} bytes)")
                    
                    # Count how many pieces peer has
                    pieces_peer_has = 0
                    for byte in bitfield_data:
                        pieces_peer_has += bin(byte).count('1')
                    print(f"      Peer has ~{pieces_peer_has} pieces")
                    
                elif first_msg.message_id == MessageType.UNCHOKE:
                    print(f"   🔓 Received: unchoke (peer is ready to send data!)")
                elif first_msg.message_id == MessageType.CHOKE:
                    print(f"   🔒 Received: choke (peer won't send data)")
                else:
                    print(f"   📨 Received: message type {first_msg.message_id}")
                
                # Send interested message
                print(f"   💌 Sending interested message...")
                conn.send_message(build_interested())
                print(f"   ✅ Sent interested")
                
            except Exception as e:
                print(f"   ⚠️  Failed to exchange messages: {e}")
            
            # Close connection
            conn.close()
            print(f"   ✅ Connection closed cleanly")
            print()
            
        except Exception as e:
            print(f"   ❌ Failed: {e}")
            print()
            continue
    
    # Summary
    print("=" * 70)
    print("TEST SUMMARY")
    print("=" * 70)
    print()
    print(f"Peers contacted: {max_attempts}")
    print(f"Successful handshakes: {successful_handshakes}")
    print()
    
    if successful_handshakes > 0:
        print("✅ PEER WIRE PROTOCOL WORKING!")
        print()
        print("What happened:")
        print("  1. Connected to peer via TCP")
        print("  2. Exchanged 68-byte handshake")
        print("  3. Verified infohash matches")
        print("  4. Received peer messages (bitfield, choke, etc.)")
        print("  5. Sent interested message")
        print()
        print("Next steps:")
        print("  - Implement download pipeline to request pieces")
        print("  - Verify downloaded pieces with SHA-1 hashes")
        print("  - Write pieces to disk using storage manager")
        return 0
    else:
        print("⚠️  No successful handshakes")
        print()
        print("This could mean:")
        print("  - Peers are behind firewalls")
        print("  - Peers disconnected quickly")
        print("  - Network issues")
        print()
        print("Try with a different torrent (Ubuntu/Debian have reliable peers)")
        return 1


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python test_real_peer.py <torrent_file>")
        print()
        print("Example:")
        print("  python test_real_peer.py ubuntu-22.04.torrent")
        print()
        print("You can download legal torrents from:")
        print("  - Ubuntu: https://ubuntu.com/download/alternative-downloads")
        print("  - Debian: https://www.debian.org/CD/torrent-cd/")
        print("  - Linux Mint: https://www.linuxmint.com/torrents/")
        sys.exit(1)
    
    torrent_path = sys.argv[1]
    
    if not Path(torrent_path).exists():
        print(f"❌ File not found: {torrent_path}")
        sys.exit(1)
    
    sys.exit(test_peer_wire(torrent_path))
