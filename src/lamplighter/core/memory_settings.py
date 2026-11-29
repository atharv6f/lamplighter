"""The settings of memory: whether it is on, and how much of it a run may use."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MemorySettings:
    """The `[memory]` table of the settings file.

    `max_index_tokens` is the most the memory index in the prompt may take,
    by the fixed rate of `[context]`. `recall_max` is the most items one
    recall gives, and `max_per_run` the most facts one run may propose.
    """

    enabled: bool
    max_index_tokens: int
    recall_max: int
    max_per_run: int
