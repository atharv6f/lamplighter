"""The name shown for a model is made from its file's name, or a server's for it."""

from pathlib import PurePath

import pytest

from lamplighter.adapters.model_file_names import named, tagged


@pytest.mark.parametrize(
    ("file", "shown", "size"),
    [
        ("granite-4.0-h-tiny-Q4_K_M.gguf", "Granite 4.0 H Tiny", "Q4_K_M"),
        ("gemma-3-12b-it-Q8_0.gguf", "Gemma 3 12B IT", "Q8_0"),
        ("gpt-oss-20b-MXFP4.gguf", "GPT OSS 20B", "MXFP4"),
        ("Made-Up-1.5-30B-INT4-Q4_K.gguf", "Made Up 1.5 30B", "INT4-Q4_K"),
        ("lfm2.5-8b-a1b.gguf", "LFM2.5 8B A1B", ""),
        ("smollm3-3b.gguf", "SmolLM3 3B", ""),
        ("made-up-v1.5.gguf", "Made Up v1.5", ""),
        # A word with a capital is as its maker wrote it.
        ("MadeUp-xLarge-7B.gguf", "MadeUp xLarge 7B", ""),
    ],
)
def test_a_file_in_small_letters_is_shown_as_makers_write(
    file: str, shown: str, size: str
) -> None:
    assert named(PurePath(file)) == (shown, size)


@pytest.mark.parametrize(
    ("called", "shown"),
    [
        ("deepseek-r1:8b", "DeepSeek R1 8B"),
        ("qwen2.5-coder:7b-instruct-q4_K_M", "Qwen2.5 Coder 7B Instruct Q4_K_M"),
        ("hf.co/maker/Made-Up-4B-GGUF:Q4_K_M", "Made Up 4B Q4_K_M"),
        ("maker/made-up", "Made Up"),
    ],
)
def test_a_server_s_name_is_shown_without_its_maker_and_marks(
    called: str, shown: str
) -> None:
    assert tagged(called) == shown
