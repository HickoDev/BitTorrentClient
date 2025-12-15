"""Helper script to create a simple test torrent file for testing"""

import hashlib
from pathlib import Path
from bt.bencode import bencode


def create_test_torrent(output_path: str = "test.torrent"):
    """Create a minimal valid torrent file for testing"""
    
    # Create a simple single-file torrent
    info_dict = {
        b'name': b'test_file.txt',
        b'piece length': 16384,  # 16 KB pieces
        b'pieces': hashlib.sha1(b'dummy content').digest(),  # One piece hash
        b'length': 13  # Size of "dummy content"
    }
    
    torrent_dict = {
        b'announce': b'http://tracker.example.com:6969/announce',
        b'announce-list': [
            [b'http://tracker1.example.com/announce'],
            [b'http://tracker2.example.com/announce']
        ],
        b'comment': b'Test torrent for development',
        b'created by': b'BitTorrent Client Dev',
        b'info': info_dict
    }
    
    # Write the torrent file
    torrent_data = bencode(torrent_dict)
    with open(output_path, 'wb') as f:
        f.write(torrent_data)
    
    print(f"Created test torrent: {output_path}")
    print(f"Infohash: {hashlib.sha1(bencode(info_dict)).hexdigest()}")


def create_multifile_torrent(output_path: str = "multifile_test.torrent"):
    """Create a multi-file torrent for testing"""
    
    info_dict = {
        b'name': b'my_project',
        b'piece length': 16384,
        b'pieces': hashlib.sha1(b'piece1').digest() + hashlib.sha1(b'piece2').digest(),
        b'files': [
            {
                b'length': 1024,
                b'path': [b'readme.txt']
            },
            {
                b'length': 2048,
                b'path': [b'src', b'main.py']
            },
            {
                b'length': 512,
                b'path': [b'data', b'config.json']
            }
        ]
    }
    
    torrent_dict = {
        b'announce': b'http://tracker.example.com:6969/announce',
        b'info': info_dict
    }
    
    torrent_data = bencode(torrent_dict)
    with open(output_path, 'wb') as f:
        f.write(torrent_data)
    
    print(f"Created multi-file test torrent: {output_path}")
    print(f"Infohash: {hashlib.sha1(bencode(info_dict)).hexdigest()}")


if __name__ == '__main__':
    create_test_torrent()
    create_multifile_torrent()
