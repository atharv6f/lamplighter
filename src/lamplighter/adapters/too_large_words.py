"""The words model servers on this Mac have for a prompt over the window."""

# Ollama and LM Studio run other engines and pass on what each says, under
# a status and a type of their own, so only the words tell. In order: what
# llama.cpp says; Ollama's own; and three of LM Studio's.
_WORDS = (
    "exceeds the available context size",
    "exceeds the model's maximum context length",
    "prompt is longer than the context length",
    "tokens to keep from the initial prompt",
    "context length too small",
    "context length that is too small",
)


def says_too_large(message: str) -> bool:
    """Say whether an error's text is about a prompt that does not fit."""
    said = message.lower()
    return any(words in said for words in _WORDS)
