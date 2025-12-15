"""Inspect and display torrent file metadata"""

import sys
from pathlib import Path
from bt.metainfo import parse_torrent, format_infohash, format_size


def inspect_torrent(torrent_path: str):
    """Parse and display torrent metadata"""
    try:
        meta = parse_torrent(torrent_path)
        
        print("=" * 60)
        print(f"Torrent: {Path(torrent_path).name}")
        print("=" * 60)
        print()
        
        print(f"Name:          {meta.name}")
        print(f"Infohash:      {format_infohash(meta.infohash)}")
        print(f"Total Size:    {format_size(meta.total_length)}")
        print(f"Piece Length:  {format_size(meta.piece_length)}")
        print(f"Piece Count:   {len(meta.piece_hashes)}")
        print()
        
        # Tracker info
        if meta.announce:
            print(f"Primary Tracker: {meta.announce}")
        
        if meta.announce_list:
            print(f"\nBackup Trackers ({len(meta.announce_list)} tiers):")
            for i, tier in enumerate(meta.announce_list):
                print(f"  Tier {i+1}:")
                for url in tier:
                    print(f"    - {url}")
        print()
        
        # File list
        print(f"Files ({len(meta.files)}):")
        for i, file_spec in enumerate(meta.files):
            path = '/'.join(file_spec.path_segments)
            size = format_size(file_spec.length)
            print(f"  {i+1}. {path} ({size})")
        
        print()
        print("=" * 60)
        
    except Exception as e:
        print(f"Error parsing torrent: {e}", file=sys.stderr)
        return 1
    
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python inspect_torrent.py <torrent_file>")
        sys.exit(1)
    
    torrent_path = sys.argv[1]
    sys.exit(inspect_torrent(torrent_path))
