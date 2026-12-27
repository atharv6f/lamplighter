"""The rule "Always allow" would make of a command you are asked about. Pure.

It is offered only for a line that reads for sure as one plain command, and
never for a program that runs other programs: a rule for `python` would allow
everything a line of Python can do. The wall round each command stands either
way. The rule only takes away the question.
"""

import re
from collections.abc import Sequence

from lamplighter.core.action import Action
from lamplighter.core.policy import (
    NO_RULE,
    RESERVED_IDS,
    Decision,
    Rule,
    table_decision,
)
from lamplighter.core.shell_words import shell_words

_SHELL = "shell"
# A plain name found on the path. A program named by its place could be one
# that a run wrote in the work folder.
_PROGRAM = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
# Programs that run what their arguments, a file or a setting tell them to, by
# the name before any version number.
_RUNS_OTHERS = frozenset(
    [
        "ash",
        "awk",
        "bash",
        "brew",
        "builtin",
        "bundle",
        "busybox",
        "bun",
        "bunx",
        "cargo",
        "cc",
        "clang",
        "cmake",
        "command",
        "composer",
        "coproc",
        "csh",
        "dash",
        "deno",
        "do",
        "docker",
        "doas",
        "ed",
        "emacs",
        "enable",
        "env",
        "eval",
        "ex",
        "exec",
        "expect",
        "fd",
        "find",
        "fish",
        "flock",
        "gawk",
        "gcc",
        "gdb",
        "gem",
        "git",
        "go",
        "gradle",
        "irb",
        "java",
        "jjs",
        "ksh",
        "lldb",
        "login",
        "lua",
        "make",
        "man",
        "mawk",
        "mvn",
        "nano",
        "nawk",
        "nc",
        "ncat",
        "nice",
        "ninja",
        "node",
        "nohup",
        "npm",
        "npx",
        "nvim",
        "open",
        "osascript",
        "parallel",
        "perl",
        "php",
        "pip",
        "pipx",
        "pnpm",
        "podman",
        "poetry",
        "pwsh",
        "pytest",
        "python",
        "rake",
        "Rscript",
        "rsync",
        "ruby",
        "rustc",
        "sandbox-exec",
        "screen",
        "script",
        "sed",
        "sh",
        "socat",
        "source",
        "sqlite",
        "ssh",
        "su",
        "sudo",
        "swift",
        "swiftc",
        "tar",
        "tclsh",
        "tcsh",
        "time",
        "timeout",
        "tmux",
        "trap",
        "tsx",
        "uv",
        "uvx",
        "vi",
        "view",
        "vim",
        "watch",
        "wish",
        "xargs",
        "xcodebuild",
        "xcrun",
        "yarn",
        "zip",
        "zsh",
    ]
)
# What takes things away. One wrong word is enough, so each is worth a question.
_TAKES_AWAY = frozenset(
    [
        "chmod",
        "chown",
        "dd",
        "kill",
        "killall",
        "ln",
        "mv",
        "pkill",
        "rm",
        "rmdir",
        "shred",
        "srm",
        "truncate",
        "unlink",
    ]
)
_VERSION = re.compile(r"[0-9]+$")


def command_to_allow(
    action: Action, asked: Decision, rules: Sequence[Rule]
) -> tuple[str, ...] | None:
    """Give the `command` of the rule that would let such a call run, or None.

    `asked` is why this call asks. A fixed rule or the chat's mode asks
    whatever the table says, so nothing is offered then, nor where a rule of
    yours that asks or refuses would still stand above the new one.
    """
    if action.tool != _SHELL:
        return None
    if asked.rule_id != NO_RULE and asked.rule_id in RESERVED_IDS:
        return None
    line = action.args.get("command")
    words = shell_words(line) if isinstance(line, str) else None
    if words is None or not _may_be_kept(words[0]):
        return None
    command = (words[0], "*")
    rule = Rule("offered", "allow", _SHELL, command=command)
    table = [*rules, rule]
    with_it = table_decision(_SHELL, action.action_class, action.args, table)
    return command if with_it.decision == "allow" else None


def rule_for(command: Sequence[str], taken: Sequence[Rule]) -> Rule | None:
    """Give the rule that allows the command, with an id of its own.

    None when the table holds one like it already.
    """
    wanted = tuple(command)
    if any((r.decision, r.tool, r.command) == ("allow", _SHELL, wanted) for r in taken):
        return None
    base = "always_" + re.sub(r"[^a-z0-9]+", "_", wanted[0].lower())
    ids = {rule.id for rule in taken}
    count, rule_id = 1, base
    while rule_id in ids:
        count += 1
        rule_id = f"{base}_{count}"
    return Rule(rule_id, "allow", _SHELL, command=wanted)


def _may_be_kept(program: str) -> bool:
    if _PROGRAM.fullmatch(program) is None:
        return False
    named = _VERSION.sub("", program).lower()
    known = {each.lower() for each in _RUNS_OTHERS | _TAKES_AWAY}
    return named not in known
