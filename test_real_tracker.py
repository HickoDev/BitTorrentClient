"""Test tracker communication with a real torrent file.

Usage:
    python test_real_tracker.py path/to/file.torrent
"""

import sys
from pathlib import Path

from bt.metainfo import parse_torrent, format_infohash
from bt.tracker_http import announce_simple, TrackerError


def test_tracker_announce(torrent_path: str):
    """
    Test announcing to a real tracker using a real torrent file.
    
    This will:
    1. Parse the .torrent file
    2. Extract infohash and tracker URL
    3. Announce to the tracker
    4. Display the peer list
    """
    print("=" * 70)
    print("TRACKER ANNOUNCE TEST")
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
    
    # Step 2: Check for tracker URL
    if not meta.announce:
        print("❌ No tracker URL found in torrent")
        if meta.announce_list:
            print(f"   Found {len(meta.announce_list)} announce-list tiers")
            print(f"   Using first tier, first tracker")
            tracker_url = meta.announce_list[0][0]
        else:
            print("   No announce-list either. Cannot proceed.")
            return 1
    else:
        tracker_url = meta.announce
    
    print(f"🌐 Tracker URL: {tracker_url}")
    print()
    
    # Step 3: Announce to tracker
    print("📡 Announcing to tracker...")
    print("   This will send:")
    print(f"     - Infohash: {format_infohash(meta.infohash)}")
    print(f"     - Downloaded: 0 bytes")
    print(f"     - Uploaded: 0 bytes")
    print(f"     - Left: {meta.total_length:,} bytes")
    print(f"     - Event: started")
    print()
    
    try:
        response = announce_simple(
            announce_url=tracker_url,
            infohash=meta.infohash,
            total_length=meta.total_length,
            port=6881
        )
    except TrackerError as e:
        print(f"❌ Tracker announce failed: {e}")
        return 1
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return 1
    
    print("✅ Tracker responded successfully!")
    print()
    
    # Step 4: Display results
    print("=" * 70)
    print("TRACKER RESPONSE")
    print("=" * 70)
    print()
    print(f"⏱️  Re-announce interval: {response.interval} seconds ({response.interval // 60} minutes)")
    
    if response.complete is not None:
        print(f"🌱 Seeders (complete): {response.complete}")
    
    if response.incomplete is not None:
        print(f"📥 Leechers (downloading): {response.incomplete}")
    
    if response.tracker_id:
        print(f"🆔 Tracker ID: {response.tracker_id[:20]}...")
    
    print()
    print(f"👥 Peers found: {len(response.peers)}")
    print()
    
    if response.peers:
        print("Peer list (showing first 20):")
        print("-" * 70)
        for i, (ip, port) in enumerate(response.peers[:20], 1):
            print(f"  {i:2d}. {ip:15s}:{port}")
        
        if len(response.peers) > 20:
            print(f"  ... and {len(response.peers) - 20} more peers")
    else:
        print("⚠️  No peers available (torrent might be dead)")
    
    print()
    print("=" * 70)
    print("✅ TEST COMPLETED SUCCESSFULLY")
    print("=" * 70)
    print()
    print("Next steps:")
    print("  - These peers have the torrent and are ready to share")
    print("  - You can now connect to them using the peer wire protocol")
    print("  - Remember to re-announce every", response.interval, "seconds")
    
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python test_real_tracker.py <torrent_file>")
        print()
        print("Example:")
        print("  python test_real_tracker.py ubuntu-22.04.torrent")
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
    
    sys.exit(test_tracker_announce(torrent_path))
