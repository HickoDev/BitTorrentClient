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

### Command-Line Tools

```bash
# Create test torrent files
python create_test_torrents.py

# Inspect any torrent file
python inspect_torrent.py path/to/file.torrent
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
```

## Project Structure

```
BittorentClient/
├── bt/
│   ├── __init__.py
│   ├── bencode.py          # ✅ Bencode encoding/decoding
│   ├── metainfo.py         # ✅ .torrent parser + infohash
│   ├── storage.py          # ✅ Multi-file storage manager
│   ├── constants.py        # Common constants
│   └── utils.py            # Utility functions
├── tests/
│   ├── __init__.py
│   ├── test_bencode.py     # ✅ Comprehensive bencode tests
│   ├── test_metainfo.py    # ✅ Metainfo parser tests
│   └── test_storage.py     # ✅ Storage manager tests
├── create_test_torrents.py # Helper to create test torrents
├── inspect_torrent.py      # CLI tool to inspect torrents
├── pyproject.toml          # Project configuration
├── .gitignore
└── README.md
```

## Roadmap

- [x] **Milestone 1**: Bencode module
- [x] **Milestone 2**: Metainfo parser (`.torrent` files + infohash computation)
- [x] **Milestone 3**: Multi-file storage with safe path handling
- [ ] **Milestone 4**: HTTP tracker communication
- [ ] **Milestone 5**: Peer wire protocol (handshake + messages)
- [ ] **Milestone 6**: Download pipeline (pieces, blocks, verification)

## Features

### Current (Milestones 1-3)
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
- ✅ Comprehensive error handling
- ✅ Full test coverage

### Planned
- 🔲 HTTP tracker announce
- 🔲 Peer-to-peer communication
- 🔲 Piece verification and assembly
- 🔲 Download orchestration

## License

MIT

## References

- [BitTorrent Protocol Specification](http://www.bittorrent.org/beps/bep_0003.html)
- [Bencode Specification](https://wiki.theory.org/BitTorrentSpecification#Bencoding)
