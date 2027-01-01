"""Just enough of the DNS format to ask "what's here?" over Bonjour and read the answers.

Answers come from other devices, so nothing in them is trusted: every length is
checked, compressed names can only point backwards, and there's a limit on how
many records one answer may hold. Anything odd raises Bad and is ignored.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Dict, List, Tuple, Union

A, PTR, TXT, SRV = 1, 12, 16, 33
_IN = 1
_ANSWER_ME = 0x8000  # "send the answer to me, not to everyone"
MOST_RECORDS = 200


class Bad(ValueError):
    pass


@dataclass(frozen=True)
class Record:
    name: str
    type: int
    data: Union[str, Dict[str, str]]  # PTR and SRV: a name. A: an address. TXT: {key: value}


def question(name: str, kind: int = PTR) -> bytes:
    labels = b""
    for label in split_name(name):
        raw = label.encode()
        if not 0 < len(raw) < 64:
            raise Bad("label")
        labels += bytes([len(raw)]) + raw
    return struct.pack("!6H", 0, 0, 1, 0, 0, 0) + labels + b"\0" + struct.pack("!2H", kind, _IN | _ANSWER_ME)


def join_name(labels: List[str]) -> str:
    """Labels to one text. A dot inside a label ("Mr. Printer") is written "\\."."""
    return ".".join(label.replace("\\", "\\\\").replace(".", "\\.") for label in labels)


def split_name(name: str) -> List[str]:
    labels, current, escaped = [], "", False
    for char in name:
        if escaped:
            current, escaped = current + char, False
        elif char == "\\":
            escaped = True
        elif char == ".":
            labels.append(current)
            current = ""
        else:
            current += char
    return labels + [current]


def _name(packet: bytes, at: int) -> Tuple[str, int]:
    """(name, where the next thing starts)."""
    labels: List[str] = []
    after = None
    total = 0
    while True:
        if at >= len(packet):
            raise Bad("name")
        length = packet[at]
        if length & 0xC0 == 0xC0:
            if at + 1 >= len(packet):
                raise Bad("name")
            target = (length & 0x3F) << 8 | packet[at + 1]
            if after is None:
                after = at + 2
            if target >= at:  # only backwards, so it always ends
                raise Bad("name points forwards")
            at = target
        elif length & 0xC0:
            raise Bad("name")
        elif length == 0:
            return join_name(labels), at + 1 if after is None else after
        else:
            raw = packet[at + 1:at + 1 + length]
            total += length + 1
            if len(raw) != length or total > 255:
                raise Bad("name")
            labels.append(raw.decode("utf-8", "replace"))
            at += 1 + length


def _text(raw: bytes) -> Dict[str, str]:
    found: Dict[str, str] = {}
    at = 0
    while at < len(raw):
        part = raw[at + 1:at + 1 + raw[at]]
        at += 1 + raw[at]
        key, equals, value = part.partition(b"=")
        if equals and key:
            found.setdefault(key.decode("ascii", "replace").lower(), value.decode("utf-8", "replace"))
    return found


def answers(packet: bytes) -> List[Record]:
    if len(packet) < 12:
        raise Bad("short")
    _id, flags, questions, *counts = struct.unpack("!6H", packet[:12])
    if not flags & 0x8000:
        return []  # someone else's question
    at = 12
    if questions > 50 or sum(counts) > MOST_RECORDS:
        raise Bad("too many")
    for _ in range(questions):
        _ignored, at = _name(packet, at)
        at += 4
    found = []
    for _ in range(sum(counts)):
        name, at = _name(packet, at)
        if at + 10 > len(packet):
            raise Bad("record")
        kind, _class, _ttl, length = struct.unpack("!HHIH", packet[at:at + 10])
        at += 10
        if at + length > len(packet):
            raise Bad("record")
        raw = packet[at:at + length]
        if kind == PTR:
            found.append(Record(name, kind, _name(packet, at)[0]))
        elif kind == SRV and length > 6:
            found.append(Record(name, kind, _name(packet, at + 6)[0]))
        elif kind == TXT:
            found.append(Record(name, kind, _text(raw)))
        elif kind == A and length == 4:
            found.append(Record(name, kind, ".".join(str(byte) for byte in raw)))
        at += length
    return found
