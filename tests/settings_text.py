"""Made-up settings files as text, for tests of the settings loader."""

import dataclasses

from lamplighter.app.config import Config
from lamplighter.ports import ModelProfile

# The policy of lamplighter.toml: reads and file changes run, all else asks.
POLICY = """
[policy]
approval_minutes = 30

[[policy.rules]]
id = "reads"
decision = "allow"
action_class = "read"

[[policy.rules]]
id = "file_changes"
decision = "allow"
action_class = "reversible_write"
"""

GOOD = (
    """
[[models]]
name = "frontier"
adapter = "anthropic"
model = "made-up-1"
window = 200_000
max_output = 2_000
tool_calls = true
cache_hints = 4
count_error_permille = 25
concurrent_requests = 4
[models.prices]
input_uncached = 4_000_000
cache_read = 200_000
cache_write = 5_000_000
output = 20_000_000

[[routes]]
id = "default"
when = "always"
models = ["frontier"]

[store]
dir = "~/.lamplighter"
max_record_bytes = 4_194_304
max_blob_bytes = 67_108_864

[run]
system = "You are a made-up helper."
# What stops a trial of the bench. A run of yours is held to none of these.
max_steps = 40
max_seconds = 1_200
max_tokens = 1_000_000
max_micro_dollars = 1_000_000
model_max_output = 1_000
model_deadline_ms = 600_000
model_retries = 2
cancel_bound_ms = 800
# The share, in thousandths, of the steps and seconds a model below the top
# of its ladder may use before the run moves up. A run moves up when its model
# fails, and one that keeps working without finishing never fails, so without
# a share the model above would never be tried. 1_000 turns the share off.
ladder_share_permille = 500

[tools]
work_dir = "~/made-up-work"
scratch_dir = "~/made-up-scratch"
shell_path = "/usr/bin:/bin"
shell_default_seconds = 120
shell_max_seconds = 600
output_cap_chars = 30_000
fetch_max_bytes = 5_242_880
fetch_seconds = 30

[service]

[sub_runs]
offered = true

[traces]
phoenix_url = "http://127.0.0.1:6006"
project = "made-up-project"

[context]
own_dir = "~/made-up-own"
max_prompt_tokens = 100_000
keep_recent_permille = 250
after_reduction_permille = 500
result_permille = 250
pinned_user_permille = 125
summary_max_output = 8_000
estimate_bytes_per_token = 2
max_instructions_tokens = 4_000
max_skills_index_tokens = 2_000

[memory]
enabled = false
max_index_tokens = 2_000
recall_max = 10
max_per_run = 10

[checks]
scratch_dir = "~/made-up-checks"
"""
    + POLICY
)


# A model on this Mac, with made-up weights, and a private route to it.
# Added to GOOD it makes a table that uses both kinds of model.
LOCAL = """
[[models]]
name = "local"
adapter = "openai_chat"
model = "local"
base_url = "http://127.0.0.1:9931"
window = 65_536
max_output = 16_000
tool_calls = true
cache_hints = 0
count_error_permille = 0
concurrent_requests = 2
weights_sha256 = "%s"
server = "llama.cpp b12826"
server_dir = "~/lamplighter-models/llama"
count = "llama_cpp"
call_markers = ["<tool_call>", "<function="]
""" % ("0" * 64)

PRIVATE_ROUTE = """
[[routes]]
id = "private"
when = "private"
models = ["local"]
"""


# A browser with made-up images, and one site of each kind.
_DIGESTS = ("a" * 64, "b" * 64)
BROWSER = f"""
[browser]
image = "made-up/browser@sha256:{_DIGESTS[0]}"
guard_image = "made-up/guard:1.0@sha256:{_DIGESTS[1]}"
result_cap_chars = 12_000
page_seconds = 30
action_ms = 5_000
life_minutes = 60
net_cap_mb = 200
restarts = 2
chromium_sandbox = true
docker = "/usr/local/bin/docker"
node = "/opt/made-up/bin/node"
refused_networks = ["203.0.113.7/32"]

[browser.sites.docs]
origins = ["https://docs.example.com"]

[browser.sites.mail]
origins = ["https://mail.example.com", "https://login.example.com"]
signed_in = true
"""


def with_browser(base: str = GOOD) -> str:
    """Give the settings with the browser's section at their end."""
    return base + BROWSER


def without_browser(text: str) -> str:
    """Give settings text with its [browser] section and its sites taken out.

    The repo's settings have a browser, and a test of what happens without
    one, or that adds its own, starts from them with it taken out.
    """
    kept: list[str] = []
    inside = False
    for line in text.splitlines(keepends=True):
        if line.startswith("["):
            inside = line.startswith(("[browser]", "[browser."))
        if not inside:
            kept.append(line)
    return "".join(kept)


def with_local(base: str = GOOD) -> str:
    """Give the settings with the local model and a private route before the default."""
    at = base.index("[[routes]]")
    return base[:at] + LOCAL.lstrip() + "\n" + PRIVATE_ROUTE.lstrip() + "\n" + base[at:]


def with_local_first() -> str:
    """Give the settings with the local model as the main one, the paid one after it."""
    paid = 'when = "always"\nmodels = ["frontier"]'
    text = with_local()
    assert text.count(paid) == 1
    return text.replace(paid, 'when = "always"\nmodels = ["local", "frontier"]')


def with_only_local() -> str:
    """Give the settings with the local model as the only one chats use."""
    return with_local_first().replace('["local", "frontier"]', '["local"]')


def with_paid_first() -> str:
    """Give the settings with the paid model as the main one, the local one after it."""
    text = with_local()
    paid = 'when = "always"\nmodels = ["frontier"]'
    assert text.count(paid) == 1
    return text.replace(paid, 'when = "always"\nmodels = ["frontier", "local"]')


def with_profile(config: Config, profile: ModelProfile) -> Config:
    """Give the settings with the profile of the model an ordinary run starts on."""
    first = config.default_model()
    models = tuple(
        dataclasses.replace(entry, profile=profile) if entry == first else entry
        for entry in config.models
    )
    return dataclasses.replace(config, models=models)


def labelled(text: str, name: str, label: str) -> str:
    """Give `text` with `label` as the label of the model `name`."""
    table = f'name = "{name}"\n'
    assert text.count(table) == 1, f"one table names {name}"
    return text.replace(table, f'{table}label = "{label}"\n')


def with_setting(text: str, name: str, value: int) -> str:
    """Give the settings text with this value where `name` is set, else in `[run]`."""
    lines = text.splitlines()
    old = next((line for line in lines if line.startswith(f"{name} =")), None)
    if old is None:
        return text.replace("[run]\n", f"[run]\n{name} = {value}\n")
    return text.replace(old, f"{name} = {value}")
