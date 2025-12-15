"""Utility functions"""

import random
import string
from .constants import PEER_ID_PREFIX


def generate_peer_id() -> bytes:
    """Generate a 20-byte peer ID"""
    random_part = ''.join(random.choices(string.digits, k=12))
    return PEER_ID_PREFIX + random_part.encode('ascii')
