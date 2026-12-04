"""Reports how a base's tokenizer reads the screen's prompts and answers, offline.

Run in the screen's env by `lamplighter screen base add`:

    <env>/bin/python -I models/screen/screen_tokens.py BASE PROMPTS

PROMPTS is a JSON list of prompts. It prints one JSON object: the ids of
" yes" and of " no" alone, and for each prompt its ids as the server reads
it, its ids with each answer as training reads them, the count of ids
training masks, and the text the template renders for each, so the
harness can check they agree.
"""

import json
import sys
from pathlib import Path

from mlx_lm.utils import load_tokenizer

ANSWERS = (" yes", " no")


def report(base: Path, prompts: list[str]) -> dict[str, object]:
    """Give the ids and the rendered texts of each prompt and answer."""
    tokenizer = load_tokenizer(base)
    rows: list[dict[str, object]] = []
    for prompt in prompts:
        row: dict[str, object] = {"prompt": tokenizer.encode(prompt)}
        asked = [{"role": "user", "content": prompt}]
        # The call MLX-LM's completions dataset makes for the masked part
        # of a row when it is told to mask the prompt.
        row["masked"] = len(
            tokenizer.apply_chat_template(
                asked, add_generation_prompt=True, return_dict=False
            )
        )
        for answer in ANSWERS:
            messages = [
                {"role": "user", "content": prompt},
                {"role": "assistant", "content": answer},
            ]
            word = answer.strip()
            # The same call MLX-LM's completions dataset makes for a row.
            row[f"with_{word}"] = tokenizer.apply_chat_template(
                messages, return_dict=False
            )
            row[f"rendered_{word}"] = tokenizer.apply_chat_template(
                messages, tokenize=False
            )
        rows.append(row)
    return {
        "yes": tokenizer.encode(" yes", add_special_tokens=False),
        "no": tokenizer.encode(" no", add_special_tokens=False),
        "rows": rows,
    }


if __name__ == "__main__":
    prompts = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(json.dumps(report(Path(sys.argv[1]), prompts)))
