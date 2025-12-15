"""Tests for bencode module"""

import pytest
from bt.bencode import bdecode, bencode, BencodeError


class TestBencodeIntegers:
    """Test integer encoding/decoding"""
    
    def test_decode_positive_int(self):
        assert bdecode(b'i42e') == 42
        assert bdecode(b'i0e') == 0
        assert bdecode(b'i123456789e') == 123456789
    
    def test_decode_negative_int(self):
        assert bdecode(b'i-42e') == -42
        assert bdecode(b'i-1e') == -1
    
    def test_encode_positive_int(self):
        assert bencode(42) == b'i42e'
        assert bencode(0) == b'i0e'
        assert bencode(123456789) == b'i123456789e'
    
    def test_encode_negative_int(self):
        assert bencode(-42) == b'i-42e'
        assert bencode(-1) == b'i-1e'
    
    def test_decode_invalid_leading_zero(self):
        with pytest.raises(BencodeError, match="leading zeros"):
            bdecode(b'i03e')
        with pytest.raises(BencodeError, match="leading zeros"):
            bdecode(b'i00e')
    
    def test_decode_invalid_negative_zero(self):
        with pytest.raises(BencodeError, match="-0"):
            bdecode(b'i-0e')
    
    def test_decode_invalid_no_ending(self):
        with pytest.raises(BencodeError):
            bdecode(b'i42')
    
    def test_decode_invalid_empty(self):
        with pytest.raises(BencodeError):
            bdecode(b'ie')
    
    def test_roundtrip_int(self):
        for val in [0, 1, -1, 42, -42, 999999, -999999]:
            assert bdecode(bencode(val)) == val


class TestBencodeByteStrings:
    """Test byte string encoding/decoding"""
    
    def test_decode_byte_string(self):
        assert bdecode(b'4:spam') == b'spam'
        assert bdecode(b'0:') == b''
        assert bdecode(b'10:helloworld') == b'helloworld'
    
    def test_encode_byte_string(self):
        assert bencode(b'spam') == b'4:spam'
        assert bencode(b'') == b'0:'
        assert bencode(b'helloworld') == b'10:helloworld'
    
    def test_encode_python_string(self):
        # Python strings should be encoded as UTF-8
        assert bencode('spam') == b'4:spam'
        assert bencode('hello') == b'5:hello'
    
    def test_decode_invalid_no_colon(self):
        with pytest.raises(BencodeError, match="no colon"):
            bdecode(b'4spam')
    
    def test_decode_invalid_length_exceeds(self):
        with pytest.raises(BencodeError, match="exceeds"):
            bdecode(b'10:spam')
    
    def test_decode_invalid_leading_zero_length(self):
        with pytest.raises(BencodeError, match="leading zeros"):
            bdecode(b'04:spam')
    
    def test_roundtrip_bytes(self):
        for val in [b'', b'test', b'hello world', b'\x00\x01\x02', b'a' * 1000]:
            assert bdecode(bencode(val)) == val


class TestBencodeLists:
    """Test list encoding/decoding"""
    
    def test_decode_empty_list(self):
        assert bdecode(b'le') == []
    
    def test_decode_list_of_ints(self):
        assert bdecode(b'li1ei2ei3ee') == [1, 2, 3]
    
    def test_decode_list_of_strings(self):
        assert bdecode(b'l4:spam4:eggse') == [b'spam', b'eggs']
    
    def test_decode_nested_list(self):
        assert bdecode(b'lli1ei2eeli3ei4eee') == [[1, 2], [3, 4]]
    
    def test_decode_mixed_list(self):
        assert bdecode(b'li42e4:spam3:fooe') == [42, b'spam', b'foo']
    
    def test_encode_empty_list(self):
        assert bencode([]) == b'le'
    
    def test_encode_list_of_ints(self):
        assert bencode([1, 2, 3]) == b'li1ei2ei3ee'
    
    def test_encode_list_of_bytes(self):
        assert bencode([b'spam', b'eggs']) == b'l4:spam4:eggse'
    
    def test_encode_nested_list(self):
        assert bencode([[1, 2], [3, 4]]) == b'lli1ei2eeli3ei4eee'
    
    def test_decode_invalid_no_ending(self):
        with pytest.raises(BencodeError):
            bdecode(b'li1ei2e')
    
    def test_roundtrip_list(self):
        for val in [[], [1], [1, 2, 3], [b'a', b'b'], [[1]], [[1, 2], [3, 4]]]:
            assert bdecode(bencode(val)) == val


class TestBencodeDicts:
    """Test dictionary encoding/decoding"""
    
    def test_decode_empty_dict(self):
        assert bdecode(b'de') == {}
    
    def test_decode_simple_dict(self):
        result = bdecode(b'd3:foo3:bar4:spam4:eggse')
        assert result == {b'foo': b'bar', b'spam': b'eggs'}
    
    def test_decode_dict_with_int_value(self):
        result = bdecode(b'd3:agei25ee')
        assert result == {b'age': 25}
    
    def test_decode_nested_dict(self):
        result = bdecode(b'd4:dictd3:key5:valueee')
        assert result == {b'dict': {b'key': b'value'}}
    
    def test_decode_dict_with_list(self):
        result = bdecode(b'd4:listli1ei2ei3eee')
        assert result == {b'list': [1, 2, 3]}
    
    def test_encode_empty_dict(self):
        assert bencode({}) == b'de'
    
    def test_encode_dict_sorts_keys(self):
        # Keys should be sorted by byte value
        result = bencode({b'z': 1, b'a': 2, b'm': 3})
        assert result == b'd1:ai2e1:mi3e1:zi1ee'
    
    def test_encode_dict_with_string_keys(self):
        # String keys should work and be sorted
        result = bencode({'foo': 'bar', 'spam': 'eggs'})
        assert result == b'd3:foo3:bar4:spam4:eggse'
    
    def test_encode_dict_complex(self):
        data = {
            b'age': 25,
            b'name': b'alice',
            b'items': [1, 2, 3]
        }
        encoded = bencode(data)
        decoded = bdecode(encoded)
        assert decoded == data
    
    def test_decode_invalid_key_not_sorted(self):
        # Keys must be sorted
        with pytest.raises(BencodeError, match="not sorted"):
            bdecode(b'd1:zi1e1:ai2ee')
    
    def test_decode_invalid_non_string_key(self):
        with pytest.raises(BencodeError, match="key must be"):
            bdecode(b'di1e5:valuee')
    
    def test_decode_invalid_no_ending(self):
        with pytest.raises(BencodeError):
            bdecode(b'd3:foo3:bar')
    
    def test_roundtrip_dict(self):
        for val in [{}, {b'a': 1}, {b'a': 1, b'b': 2}, {b'x': [1, 2, 3]}]:
            assert bdecode(bencode(val)) == val


class TestBencodeMixed:
    """Test complex mixed structures"""
    
    def test_torrent_like_structure(self):
        """Test a structure similar to .torrent files"""
        data = {
            b'announce': b'http://tracker.example.com:8080/announce',
            b'info': {
                b'name': b'example.txt',
                b'piece length': 262144,
                b'pieces': b'\x12\x34\x56\x78' * 5,  # Mock piece hashes
                b'length': 1048576,
            }
        }
        encoded = bencode(data)
        decoded = bdecode(encoded)
        assert decoded == data
    
    def test_deeply_nested(self):
        data = {
            b'level1': {
                b'level2': {
                    b'level3': {
                        b'data': [1, 2, 3]
                    }
                }
            }
        }
        assert bdecode(bencode(data)) == data
    
    def test_list_of_dicts(self):
        data = [
            {b'name': b'alice', b'age': 25},
            {b'name': b'bob', b'age': 30}
        ]
        assert bdecode(bencode(data)) == data


class TestBencodeErrors:
    """Test error handling"""
    
    def test_decode_non_bytes_input(self):
        with pytest.raises(BencodeError, match="must be bytes"):
            bdecode("not bytes")
    
    def test_decode_empty_input(self):
        with pytest.raises(BencodeError):
            bdecode(b'')
    
    def test_decode_invalid_marker(self):
        with pytest.raises(BencodeError, match="Invalid marker"):
            bdecode(b'x')
    
    def test_decode_extra_data(self):
        with pytest.raises(BencodeError, match="Extra data"):
            bdecode(b'i1ei2e')
    
    def test_encode_invalid_type(self):
        with pytest.raises(BencodeError, match="Cannot encode"):
            bencode(object())
    
    def test_encode_dict_invalid_key_type(self):
        with pytest.raises(BencodeError, match="keys must be"):
            bencode({123: 'value'})


class TestBencodeEdgeCases:
    """Test edge cases"""
    
    def test_large_integer(self):
        val = 123456789012345678901234567890
        assert bdecode(bencode(val)) == val
    
    def test_binary_data(self):
        """Test with actual binary data (not just ASCII)"""
        data = bytes(range(256))
        assert bdecode(bencode(data)) == data
    
    def test_unicode_in_string(self):
        """Test UTF-8 encoding of strings"""
        data = "hello 世界"
        encoded = bencode(data)
        # Length should be byte length, not character length
        expected_bytes = "hello 世界".encode('utf-8')
        assert encoded == str(len(expected_bytes)).encode('ascii') + b':' + expected_bytes
    
    def test_empty_structures(self):
        """Test all empty structures"""
        assert bdecode(bencode(b'')) == b''
        assert bdecode(bencode([])) == []
        assert bdecode(bencode({})) == {}
    
    def test_key_ordering_ascii(self):
        """Test that keys are sorted by byte value, not alphabetically"""
        data = {b'a': 1, b'A': 2, b'b': 3}
        encoded = bencode(data)
        # Capital letters come before lowercase in ASCII
        assert encoded == b'd1:Ai2e1:ai1e1:bi3ee'
