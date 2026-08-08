"""Turn a raw error message into a 'fingerprint' so repeats collapse together.

    "database timeout on db-9278 after 500ms"  ->  "database timeout on db-<NUM> after <NUM>ms"
    "database timeout on db-7 after 900ms"      ->  "database timeout on db-<NUM> after <NUM>ms"

Same fingerprint = same problem = one group.
"""
import re
import hashlib

_UUID = re.compile(r'\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b')
_HEX  = re.compile(r'\b0x[0-9a-fA-F]+\b')
_IP   = re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b')
_NUM  = re.compile(r'\d+')


def normalize(message: str) -> str:
    """Blank out the parts that change every time (ids, numbers, ips)."""
    m = message
    m = _UUID.sub('<UUID>', m)   # order matters: uuid/ip before plain numbers
    m = _HEX.sub('<HEX>', m)
    m = _IP.sub('<IP>', m)
    m = _NUM.sub('<NUM>', m)
    return m.strip()


def fingerprint(message: str):
    """Return (short_hash, readable_pattern) for a message."""
    pattern = normalize(message)
    fp = hashlib.sha1(pattern.encode()).hexdigest()[:16]
    return fp, pattern
