"""The most tokens one model's prompt may hold. Pure."""


def prompt_limit(window: int, max_output: int, max_prompt_tokens: int) -> int:
    """Give the model's window less the run's output allowance, or the cap if smaller.

    The window holds the prompt and the reply together, so the reply's
    allowance is kept out of it. The cap keeps a working prompt far below a
    window of a million tokens, which would cost much at every step.
    """
    return min(window - max_output, max_prompt_tokens)
