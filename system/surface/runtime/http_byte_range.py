"""Single-range HTTP byte-range parsing shared by the media hosts.

RFC 9110 section 14: a server may ignore a Range header it does not
understand, but a media player seeking in audio/video depends on 206
responses.  Browsers send one range at a time; multi-range requests are
ignored here (full 200), which the RFC allows, instead of building
multipart/byteranges bodies no player asks for.
"""

from __future__ import annotations

import re

_RANGE_RE = re.compile(r"^bytes=([0-9]*)-([0-9]*)$")
# 19 digits covers any real file size; longer digit strings are not a
# range this host will honour (and must not reach int() unbounded).
_MAX_DIGITS = 19


class RangeNotSatisfiableError(ValueError):
    """The requested range starts at or beyond the end of the file."""


def parse_byte_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Return inclusive (start, end), or None to serve the full body.

    Absent, malformed, multi-range and non-bytes headers return None
    (ignore, per RFC).  A syntactically valid range that cannot overlap
    the file raises RangeNotSatisfiableError so the caller answers 416
    with ``Content-Range: bytes */size`` instead of a misleading 200.
    """
    if not header or size < 0:
        return None
    match = _RANGE_RE.match(header.strip())
    if match is None:
        return None
    first, last = match.groups()
    if not first and not last:
        return None
    if len(first) > _MAX_DIGITS or len(last) > _MAX_DIGITS:
        return None
    if not first:
        # Suffix range: the last N bytes.  N == 0 overlaps nothing.
        suffix = int(last)
        if suffix == 0 or size == 0:
            raise RangeNotSatisfiableError("suffix range does not overlap file")
        return (max(0, size - suffix), size - 1)
    start = int(first)
    if start >= size:
        raise RangeNotSatisfiableError("range starts beyond end of file")
    if not last:
        return (start, size - 1)
    end = int(last)
    if end < start:
        # Invalid range-set: ignore the header rather than guess.
        return None
    return (start, min(end, size - 1))


def strong_etag(metadata) -> str:
    """Strong validator from fstat identity; changes when bytes may have."""
    return '"%x-%x-%x-%x"' % (
        metadata.st_dev,
        metadata.st_ino,
        metadata.st_size,
        metadata.st_mtime_ns,
    )


def if_range_matches(header: str | None, etag: str) -> bool:
    """True when a Range may be honoured against the current validator.

    No If-Range means the range applies.  Only the strong-ETag form is
    honoured; a weak validator or an HTTP-date never matches, so the
    caller serves the full current body instead of stitching ranges
    from two versions of the file.
    """
    if header is None:
        return True
    return header.strip() == etag
