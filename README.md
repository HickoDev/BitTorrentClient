# BitTorrent v1 Client in Python

A minimal but correct BitTorrent v1 client implementation in Python, following the official BitTorrent protocol specification.

## Project Status

### ✅ Completed: Milestone 1 - Bencode Module

The bencode encoding/decoding module is fully implemented with strict specification compliance:

- **Decode** bencoded data into Python objects (int, bytes, list, dict)
- **Encode** Python objects into bencode format
- **Strict validation**: rejects invalid formats (leading zeros, -0, malformed data)
- **Dictionary key sorting**: keys are sorted by raw byte order during encoding
- **Bytes-first design**: all dict keys are bytes, preserving torrent file semantics

### ✅ Completed: Milestone 2 - Metainfo Parser

The metainfo parser extracts and validates all metadata from `.torrent` files:

- **Parse .torrent files** into structured Python objects
- **Compute infohash** correctly via `SHA1(bencode(info_dict))`
- **Support single-file and multi-file** torrents
- **Extract piece hashes** for verification (20-byte SHA-1 per piece)
- **Parse tracker URLs** (primary + announce-list tiers)
- **Strict validation** with comprehensive error handling

### ✅ Completed: Milestone 3 - Multi-file Storage

The storage manager handles writing downloaded pieces to disk with proper multi-file support:

- **Global address space mapping** - files treated as contiguous byte array
- **Piece spanning** - handles pieces that cross file boundaries
- **Safe path handling** - prevents directory traversal and path escape attacks
- **File preallocation** - creates directory structure and reserves disk space
- **Write/read operations** - at global offsets with automatic file splitting
- **High-level API** - `TorrentStorage` class for piece and block management

### ✅ Completed: Milestone 4 - Tracker Communication

The tracker module implements both HTTP and UDP tracker protocols with automatic fallback:

- **HTTP/HTTPS trackers** - bencoded announce requests and responses
- **UDP trackers** - binary protocol (BEP 15) with connect/announce flow
- **Automatic protocol detection** - based on URL scheme (http://, https://, udp://)
- **Compact peer format** - efficient 6-byte encoding (4-byte IP + 2-byte port)
- **Tracker fallback** - tries multiple trackers until one succeeds
- **Peer list decoding** - extracts IP:port from tracker responses
- **Connection management** - UDP connection_id handling with expiration

## Installation

```bash
# Clone the repository
git clone <your-repo-url>
cd BittorentClient

# Install development dependencies
pip install -e ".[dev]"
```

## Usage

### Bencode Example

```python
from bt.bencode import bencode, bdecode

# Encode Python objects
encoded = bencode({'announce': 'http://tracker.example.com', 'length': 1024})
# b'd8:announce27:http://tracker.example.com6:lengthi1024ee'

# Decode bencode data
decoded = bdecode(b'li1ei2ei3ee')
# [1, 2, 3]

# Dictionary keys are bytes
torrent_data = bdecode(b'd4:name4:test6:lengthi1024ee')
# {b'name': b'test', b'length': 1024}
```

### Parse Torrent Files

```python
from bt.metainfo import parse_torrent, format_infohash

# Parse a .torrent file
meta = parse_torrent('ubuntu-22.04.torrent')

print(f"Name: {meta.name}")
print(f"Infohash: {format_infohash(meta.infohash)}")
print(f"Total size: {meta.total_length} bytes")
print(f"Piece count: {len(meta.piece_hashes)}")
print(f"Files: {len(meta.files)}")

# Access file structure
for file_spec in meta.files:
    path = '/'.join(file_spec.path_segments)
    print(f"  {path} - {file_spec.length} bytes")
```

### Announce to Trackers

```python
from bt.metainfo import parse_torrent
from bt.tracker import announce_simple_with_fallback

# Parse torrent
meta = parse_torrent('ubuntu-22.04.torrent')

# Collect all trackers (primary + backups)
trackers = []
if meta.announce:
    trackers.append(meta.announce)
if meta.announce_list:
    for tier in meta.announce_list:
        trackers.extend(tier)

# Announce with automatic fallback
response, working_url = announce_simple_with_fallback(
    tracker_urls=trackers,
    infohash=meta.infohash,
    total_length=meta.total_length,
    port=6881
)

print(f"Connected to: {working_url}")
print(f"Seeders: {response.complete}")
print(f"Leechers: {response.incomplete}")
print(f"Peers found: {len(response.peers)}")

for ip, port in response.peers[:10]:
    print(f"  {ip}:{port}")
```

### Command-Line Tools

```bash
# Inspect any torrent file
python inspect_torrent.py path/to/file.torrent

# Test tracker communication with real torrents
python test_real_tracker.py path/to/file.torrent
```

## Testing

Run the test suite with pytest:

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=bt --cov-report=html

# Run specific test file
pytest tests/test_bencode.py
pytest tests/test_metainfo.py
pytest tests/test_storage.py
pytest tests/test_tracker_http.py
pytest tests/test_tracker_udp.py
pytest tests/test_tracker.py
```

## Project Structure

```
BittorentClient/
├── bt/
│   ├── __init__.py
│   ├── bencode.py          # ✅ Bencode encoding/decoding
│   ├── metainfo.py         # ✅ .torrent parser + infohash
│   ├── storage.py          # ✅ Multi-file storage manager
│   ├── tracker_http.py     # ✅ HTTP/HTTPS tracker protocol
│   ├── tracker_udp.py      # ✅ UDP tracker protocol (BEP 15)
│   ├── tracker.py          # ✅ Unified tracker interface
│   ├── constants.py        # Common constants
│   └── utils.py            # Utility functions
├── tests/
│   ├── __init__.py
│   ├── test_bencode.py     # ✅ Comprehensive bencode tests
│   ├── test_metainfo.py    # ✅ Metainfo parser tests
│   ├── test_storage.py     # ✅ Storage manager tests
│   ├── test_tracker_http.py # ✅ HTTP tracker tests
│   ├── test_tracker_udp.py  # ✅ UDP tracker tests
│   └── test_tracker.py      # ✅ Unified tracker + fallback tests
├── test_real_tracker.py    # Test with real torrents
├── inspect_torrent.py      # CLI tool to inspect torrents
├── pyproject.toml          # Project configuration
├── .gitignore
└── README.md
```

## Roadmap

- [x] **Milestone 1**: Bencode module
- [x] **Milestone 2**: Metainfo parser (`.torrent` files + infohash computation)
- [x] **Milestone 3**: Multi-file storage with safe path handling
- [x] **Milestone 4**: Tracker communication (HTTP/HTTPS + UDP with fallback)
- [ ] **Milestone 5**: Peer wire protocol (handshake + messages)
- [ ] **Milestone 6**: Download pipeline (pieces, blocks, verification)

## Features

### Current (Milestones 1-4)
- ✅ Bencode encode/decode with strict validation
- ✅ Dictionary key sorting by raw bytes
- ✅ `.torrent` file parsing
- ✅ SHA-1 infohash computation
- ✅ Single-file and multi-file torrent support
- ✅ Piece hash extraction and validation
- ✅ Tracker URL parsing (announce + announce-list)
- ✅ Multi-file storage with global address space mapping
- ✅ Piece spanning across file boundaries
- ✅ Secure path validation (prevents traversal attacks)
- ✅ File preallocation and directory creation
- ✅ HTTP/HTTPS tracker communication (bencoded protocol)
- ✅ UDP tracker communication (BEP 15 binary protocol)
- ✅ Automatic protocol detection (http/https/udp)
- ✅ Tracker fallback support (tries multiple trackers)
- ✅ Compact peer list decoding (6-byte format)
- ✅ Comprehensive error handling
- ✅ Full test coverage

### Planned
- 🔲 Peer wire protocol (handshake + messages)
- 🔲 Piece verification and assembly
- 🔲 Download orchestration

## License

MIT

## References

- [BitTorrent Protocol Specification](http://www.bittorrent.org/beps/bep_0003.html)
- [Bencode Specification](https://wiki.theory.org/BitTorrentSpecification#Bencoding)
