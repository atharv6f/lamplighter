"""Downloads a base at one revision, converts it to bfloat16 MLX, and adds the template.

Run in the screen's env by `lamplighter screen base add`, with network:

    <env>/bin/python -I models/screen/screen_base.py DOWNLOAD OUT REPO REVISION

It deletes the download once the base is converted, and prints one JSON
line: the licence the repository's card names, or null.
"""

import json
import shutil
import sys
from pathlib import Path

from huggingface_hub import snapshot_download
from mlx_lm.convert import convert
from mlx_lm.utils import DEFAULT_ALLOW_PATTERNS

# MLX-LM's completions format renders each training row through the
# tokenizer's chat template. With this one the tokens trained on are the
# prompt's and the answer's alone, which are the tokens the server reads,
# since /v1/completions applies no template.
TEMPLATE = (
    "{{ messages[0]['content'] }}"
    "{% if messages|length > 1 %}{{ messages[1]['content'] }}{% endif %}"
)


def card_licence(card: Path) -> str | None:
    """Give the `license` of a model card's front matter, or None."""
    try:
        lines = card.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            return None
        key, _, value = line.partition(":")
        if key.strip() == "license":
            return value.strip() or None
    return None


def main(download: Path, out: Path, repo: str, revision: str) -> None:
    """Make the base folder `out` from the repository at the revision."""
    snapshot_download(
        repo,
        revision=revision,
        local_dir=download,
        allow_patterns=[*DEFAULT_ALLOW_PATTERNS, "README.md"],
    )
    licence = card_licence(download / "README.md")
    convert(str(download), str(out), dtype="bfloat16")
    shutil.rmtree(download)
    (out / "chat_template.jinja").write_text(TEMPLATE, encoding="utf-8")
    print(json.dumps({"licence": licence}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
