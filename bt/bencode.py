"""Bencode encoding and decoding for BitTorrent protocol.

Bencode supports four data types:
- Integers: i<number>e (e.g., i42e)
- Byte strings: <length>:<bytes> (e.g., 4:spam)
- Lists: l<items>e (e.g., l4:spam4:eggse)
- Dictionaries: d<key><value>...e (keys must be byte strings, sorted)
"""


class BencodeError(ValueError):
    """Raised when bencode decoding or encoding fails"""
    pass


def bdecode(data: bytes) -> any:
    """
    Decode bencoded bytes into Python objects.
    
    Args:
        data: Bencoded bytes to decode
        
    Returns:
        Decoded Python object (int, bytes, list, or dict)
        
    Raises:
        BencodeError: If data is malformed
    """
    if not isinstance(data, (bytes, bytearray)):
        raise BencodeError("Input must be bytes or bytearray")
    
    def decode_int(data: bytes, pos: int) -> tuple[int, int]:
        """Decode integer starting at position pos"""
        try:
            end = data.index(b'e', pos)
        except ValueError:
            raise BencodeError("Invalid integer: no ending 'e'")
        
        num_str = data[pos:end]
        if not num_str:
            raise BencodeError("Invalid integer: empty value")
        
        # Check for invalid formats
        if num_str == b'-0':
            raise BencodeError("Invalid integer: -0 is not allowed")
        if len(num_str) > 1 and num_str[0:1] == b'0':
            raise BencodeError("Invalid integer: leading zeros not allowed")
        if len(num_str) > 2 and num_str[0:1] == b'-' and num_str[1:2] == b'0':
            raise BencodeError("Invalid integer: leading zeros not allowed")
        
        try:
            value = int(num_str)
        except ValueError:
            raise BencodeError(f"Invalid integer: {num_str}")
        
        return value, end + 1
    
    def decode_bytes(data: bytes, pos: int) -> tuple[bytes, int]:
        """Decode byte string starting at position pos"""
        try:
            colon = data.index(b':', pos)
        except ValueError:
            raise BencodeError("Invalid byte string: no colon separator")
        
        length_str = data[pos:colon]
        if not length_str:
            raise BencodeError("Invalid byte string: empty length")
        
        # Check for leading zeros
        if len(length_str) > 1 and length_str[0:1] == b'0':
            raise BencodeError("Invalid byte string length: leading zeros not allowed")
        
        try:
            length = int(length_str)
        except ValueError:
            raise BencodeError(f"Invalid byte string length: {length_str}")
        
        if length < 0:
            raise BencodeError("Invalid byte string: negative length")
        
        start = colon + 1
        end = start + length
        
        if end > len(data):
            raise BencodeError("Invalid byte string: length exceeds data")
        
        return data[start:end], end
    
    def decode_list(data: bytes, pos: int) -> tuple[list, int]:
        """Decode list starting at position pos"""
        items = []
        while pos < len(data) and data[pos:pos+1] != b'e':
            item, pos = decode_value(data, pos)
            items.append(item)
        
        if pos >= len(data):
            raise BencodeError("Invalid list: no ending 'e'")
        
        return items, pos + 1
    
    def decode_dict(data: bytes, pos: int) -> tuple[dict, int]:
        """Decode dictionary starting at position pos"""
        items = {}
        last_key = None
        
        while pos < len(data) and data[pos:pos+1] != b'e':
            # Decode key (must be byte string)
            if pos >= len(data) or data[pos:pos+1] not in b'0123456789':
                raise BencodeError("Invalid dictionary: key must be byte string")
            
            key, pos = decode_bytes(data, pos)
            
            # Check key ordering (must be strictly sorted, no duplicates)
            if last_key is not None and key <= last_key:
                raise BencodeError("Invalid dictionary: keys must be strictly sorted (no duplicates)")
            last_key = key
            
            # Decode value
            if pos >= len(data):
                raise BencodeError("Invalid dictionary: missing value")
            
            value, pos = decode_value(data, pos)
            items[key] = value
        
        if pos >= len(data):
            raise BencodeError("Invalid dictionary: no ending 'e'")
        
        return items, pos + 1
    
    def decode_value(data: bytes, pos: int) -> tuple[any, int]:
        """Decode a single value starting at position pos"""
        if pos >= len(data):
            raise BencodeError("Unexpected end of data")
        
        marker = data[pos:pos+1]
        
        if marker == b'i':
            return decode_int(data, pos + 1)
        elif marker == b'l':
            return decode_list(data, pos + 1)
        elif marker == b'd':
            return decode_dict(data, pos + 1)
        elif marker in b'0123456789':
            return decode_bytes(data, pos)
        else:
            raise BencodeError(f"Invalid marker: {marker}")
    
    result, pos = decode_value(data, 0)
    
    # Ensure all data was consumed
    if pos != len(data):
        raise BencodeError("Extra data after valid bencode")
    
    return result


def bencode(value: any) -> bytes:
    """
    Encode Python objects into bencode bytes.
    
    Args:
        value: Python object to encode (int, bytes, bytearray, list, tuple, dict)
        
    Returns:
        Bencoded bytes
        
    Raises:
        BencodeError: If value cannot be encoded
    """
    # bool is a subclass of int in Python, so check it first
    if isinstance(value, bool):
        raise BencodeError("Cannot encode bool")
    
    if isinstance(value, int):
        return b'i' + str(value).encode('ascii') + b'e'
    
    elif isinstance(value, (bytes, bytearray)):
        return str(len(value)).encode('ascii') + b':' + bytes(value)
    
    elif isinstance(value, str):
        # Allow strings but encode as UTF-8
        encoded = value.encode('utf-8')
        return str(len(encoded)).encode('ascii') + b':' + encoded
    
    elif isinstance(value, (list, tuple)):
        result = b'l'
        for item in value:
            result += bencode(item)
        result += b'e'
        return result
    
    elif isinstance(value, dict):
        result = b'd'
        
        # Sort keys: convert to bytes if needed, then sort by raw bytes
        sorted_items = []
        for k, v in value.items():
            if isinstance(k, bytes):
                key_bytes = k
            elif isinstance(k, str):
                key_bytes = k.encode('utf-8')
            else:
                raise BencodeError(f"Dictionary keys must be bytes or str, not {type(k)}")
            sorted_items.append((key_bytes, v))
        
        # Sort by raw byte values
        sorted_items.sort(key=lambda x: x[0])
        
        for key_bytes, v in sorted_items:
            result += bencode(key_bytes)
            result += bencode(v)
        
        result += b'e'
        return result
    
    else:
        raise BencodeError(f"Cannot encode type {type(value)}")
