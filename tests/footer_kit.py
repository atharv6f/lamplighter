"""How a reply looks with the footer the end of a run puts under it."""

from lamplighter.core.harness_texts import CHECK_NOT_RUN

PASSED_NOTHING = "\n\n[Check: pass, claims, necessary only.]"


def above_the_footer(text: str) -> str:
    """Give a reply's text above its footer, failing when it has none."""
    body, footer = text.rsplit("\n\n[Check: ", 1)
    assert footer.split("\n")[0].endswith(".]"), footer
    return body


def not_run_footed(text: str, why: str) -> str:
    """Give a notice as it is shown: under it, the verdict of a check not run."""
    line = f"[{CHECK_NOT_RUN}: the run ended because {why}.]"
    return f"{text}\n\n[Check: unknown, claims, necessary only.]\n{line}"


def passed(text: str) -> str:
    """Give a reply as it is shown when its run changed nothing and passed."""
    return f"{text}{PASSED_NOTHING}"


def passed_in_copy(text: str, workspace_id: str) -> str:
    """Give a reply as it is shown when its run passed and left its copy as it was."""
    line = (
        f"[Workspace {workspace_id}: 0 files, +0 -0. Tests: not run on this snapshot.]"
    )
    return f"{passed(text)}\n{line}"
