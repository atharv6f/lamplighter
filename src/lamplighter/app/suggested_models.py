"""Which model to suggest for a Mac, by how much memory it has.

The facts are kept here and not asked for, so that looking at a Mac sends
nothing off it. The download asks Hugging Face for each file's size and hash,
which guards the transfer. It does not guard against a repository whose owner
puts another file there: these are taken from Unsloth's own, as named here.
"""

from dataclasses import dataclass

_GIB = 1024**3


@dataclass(frozen=True, slots=True)
class SuggestedModel:
    """One model to suggest: where it is, and the least memory it runs well in.

    `short` is its name without its size, for a sentence. `size_bytes` is what
    it takes on the disk, with the file it sees images with.
    """

    short: str
    label: str
    repo: str
    file: str
    size_bytes: int
    memory_bytes: int


QWEN4 = SuggestedModel(
    short="Qwen4",
    label="Qwen4 35B",
    repo="unsloth/Qwen4-35B-A3B-GGUF",
    file="UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf",
    size_bytes=36_083_870_240,
    memory_bytes=48 * _GIB,
)
# Best first, so the first that fits is the one to suggest.
_BEST_FIRST = (
    QWEN4,
    SuggestedModel(
        short="Muse Glimmer",
        label="Muse Glimmer 1.5 30B",
        repo="unsloth/Muse-Glimmer-1.5-30B-GGUF",
        file="Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf",
        size_bytes=17_350_566_944,
        memory_bytes=32 * _GIB,
    ),
    SuggestedModel(
        short="Qwen3.5",
        label="Qwen3.5 9B",
        repo="unsloth/Qwen3.5-9B-GGUF",
        file="Qwen3.5-9B-Q4_K_M.gguf",
        size_bytes=6_598_688_544,
        memory_bytes=16 * _GIB,
    ),
)
# With less memory than this no model here does the work well.
LEAST_MEMORY_BYTES = min(model.memory_bytes for model in _BEST_FIRST)


def suggested_for(memory_bytes: int) -> SuggestedModel | None:
    """Give the best model for a Mac with this much memory, or None for none."""
    return next((m for m in _BEST_FIRST if memory_bytes >= m.memory_bytes), None)
