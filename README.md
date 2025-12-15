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

## Testing

Run the test suite with pytest:

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=bt --cov-report=html

# Run specific test file
pytest tests/test_bencode.py
```

## Project Structure

```
BittorentClient/
├── bt/
│   ├── __init__.py
│   ├── bencode.py          # ✅ Bencode encoding/decoding
│   ├── constants.py        # Common constants
│   └── utils.py            # Utility functions
├── tests/
│   ├── __init__.py
│   └── test_bencode.py     # ✅ Comprehensive bencode tests
├── pyproject.toml          # Project configuration
└── README.md
```

## Roadmap

- [x] **Milestone 1**: Bencode module
- [ ] **Milestone 2**: Metainfo parser (`.torrent` files + infohash computation)
- [ ] **Milestone 3**: Multi-file storage with safe path handling
- [ ] **Milestone 4**: HTTP tracker communication
- [ ] **Milestone 5**: Peer wire protocol (handshake + messages)
- [ ] **Milestone 6**: Download pipeline (pieces, blocks, verification)

## Features

### Current (Milestone 1)
- ✅ Bencode encode/decode with strict validation
- ✅ Dictionary key sorting by raw bytes
- ✅ Comprehensive error handling
- ✅ Full test coverage

### Planned
- 🔲 `.torrent` file parsing
- 🔲 SHA-1 infohash computation
- 🔲 Multi-file torrent support
- 🔲 HTTP tracker announce
- 🔲 Peer-to-peer communication
- 🔲 Piece verification and assembly
- 🔲 Download orchestration

## License

MIT

## References

- [BitTorrent Protocol Specification](http://www.bittorrent.org/beps/bep_0003.html)
- [Bencode Specification](https://wiki.theory.org/BitTorrentSpecification#Bencoding)
