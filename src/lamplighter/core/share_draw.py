"""Which job occurrences a candidate in share runs: a draw fixed by its inputs."""

import hashlib

# Ten thousand buckets, so that a share in thousandths falls on whole buckets.
_BUCKETS = 10_000


def in_share(candidate: str, occurrence_key: str, share_permille: int) -> bool:
    """Say whether the occurrence's first run takes the candidate.

    The same three inputs give the same answer in any process, since the
    draw is a hash of them and not a random number, so a kill and a
    restart draw the same. Raising the share keeps every key already in.
    """
    seed = f"{candidate}:{occurrence_key}".encode()
    bucket = int.from_bytes(hashlib.sha256(seed).digest()[:8], "big") % _BUCKETS
    return bucket * 1000 < share_permille * _BUCKETS
