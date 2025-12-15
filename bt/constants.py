"""Constants for BitTorrent protocol"""

# Block size for requesting pieces
BLOCK_SIZE = 16 * 1024  # 16 KiB

# Protocol identifier
PROTOCOL_NAME = b"BitTorrent protocol"

# Peer ID prefix
PEER_ID_PREFIX = b"-PC0001-"

# Socket timeouts
SOCKET_TIMEOUT = 30  # seconds

# Message IDs
MSG_CHOKE = 0
MSG_UNCHOKE = 1
MSG_INTERESTED = 2
MSG_NOT_INTERESTED = 3
MSG_HAVE = 4
MSG_BITFIELD = 5
MSG_REQUEST = 6
MSG_PIECE = 7
MSG_CANCEL = 8
