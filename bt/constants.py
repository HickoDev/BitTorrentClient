"""Constants and utilities for BitTorrent protocol"""
import random
import string

# Protocol constants
BLOCK_SIZE = 16384  # 16 KiB
PROTOCOL_NAME = b"BitTorrent protocol"
PEER_ID_PREFIX = b"-PC0001-"

def generate_peer_id() -> bytes:
    """Generate a 20-byte peer ID"""
    return PEER_ID_PREFIX + ''.join(random.choices(string.digits, k=12)).encode('ascii')
