import os
import secrets
import time
import uuid

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def uuid7() -> str:
    timestamp = int(time.time() * 1000) & 0xFFFFFFFFFFFF
    random_a = int.from_bytes(os.urandom(2), "big") & 0x0FFF
    random_b = int.from_bytes(os.urandom(8), "big") & 0x3FFFFFFFFFFFFFFF
    value = (timestamp << 80) | (0x7 << 76) | (random_a << 64) | (0b10 << 62) | random_b
    return str(uuid.UUID(int=value))


def friend_code() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(6))
