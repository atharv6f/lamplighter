"""The settings of how a prompt is built and kept inside its model's limit."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ContextSettings:
    """The `[context]` table of the settings file.

    `own_dir` is your own folder, which holds `AGENTS.md` and `skills/`, as
    an absolute path once the file is read. `max_prompt_tokens` caps every
    model's limit. The four `_permille` values are shares of a model's room
    in thousandths: the recent part kept word for word after a reduction,
    the most the prompt may hold just after one, the most one tool result
    may take, and the most your older messages may take in the pinned part.
    `summary_max_output` caps a summary's length. `estimate_bytes_per_token`
    is the fewest bytes one token is taken to cover, for text whose count is
    not known. The last two cap `AGENTS.md` and the skills index.
    """

    own_dir: str
    max_prompt_tokens: int
    keep_recent_permille: int
    after_reduction_permille: int
    result_permille: int
    pinned_user_permille: int
    summary_max_output: int
    estimate_bytes_per_token: int
    max_instructions_tokens: int
    max_skills_index_tokens: int
