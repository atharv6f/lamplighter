"""The most tokens a model's prompt may hold, and the most output it asks for. Pure."""

from lamplighter.ports import ModelProfile


def prompt_limit(window: int, max_output: int, max_prompt_tokens: int) -> int:
    """Give the model's window less the run's output allowance, or the cap if smaller.

    The window holds the prompt and the reply together, so the reply's
    allowance is kept out of it. The cap keeps a working prompt far below a
    window of a million tokens, which would cost much at every step.
    """
    return min(window - max_output, max_prompt_tokens)


def own_output(profile: ModelProfile, run_cap: int) -> int:
    """Give the most output one call of this model asks for.

    `run.model_max_output` caps every call, and no model is asked for more
    than its own `max_output`. So a small local model does not hold a
    frontier model to its own small output, as one shared number would.
    """
    return min(run_cap, profile.max_output)
