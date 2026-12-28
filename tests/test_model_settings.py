import dataclasses
import re
import tomllib
from pathlib import Path

import pytest

from lamplighter.app.config import load_config
from lamplighter.app.model_settings import PLACE, LocalServer, read_model_behaviour
from lamplighter.app.weights_source import WeightsSource
from lamplighter.core import Prices, Route
from tests.settings_text import GOOD, LOCAL, PRIVATE_ROUTE, labelled, with_local

BOTH = with_local()
ZEROS = "0" * 64


def write(folder: Path, text: str) -> Path:
    path = folder / "settings.toml"
    path.write_text(text)
    return path


def refused(folder: Path, text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_config(write(folder, text))


def test_a_table_with_a_local_model_is_read_in_the_order_of_the_file(
    tmp_path: Path,
) -> None:
    config = load_config(write(tmp_path, BOTH))
    assert [entry.name for entry in config.models] == ["frontier", "local"]
    assert config.routes == (
        Route("private", "private", ("local",)),
        Route("default", "always", ("frontier",)),
    )
    local = config.models[1]
    assert local.prices is None
    assert local.local == LocalServer(
        base_url="http://127.0.0.1:9931",
        weights_sha256=ZEROS,
        server="llama.cpp b12826",
        server_dir="~/lamplighter-models/llama",
        count="llama_cpp",
        call_markers=("<tool_call>", "<function="),
        thinking_cap=None,
    )
    assert local.local is not None and local.local.kind == "llama.cpp"
    assert config.default_model().name == "frontier"


def test_the_core_gets_a_local_model_at_a_price_of_zero(tmp_path: Path) -> None:
    # Its replies then carry a cost of 0, so a local run's cost is known,
    # while the entry itself keeps no prices and its record stays the same.
    frontier, local = load_config(write(tmp_path, BOTH)).models
    assert local.prices is None
    assert local.named().prices == Prices(0, 0, 0, 0)
    assert frontier.named().prices == frontier.prices
    assert frontier.prices is not None and frontier.prices.output > 0


def test_only_a_local_model_stays_on_this_mac(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, BOTH))
    stays = {entry.name: entry.profile.stays_on_mac for entry in config.models}
    assert stays == {"frontier": False, "local": True}


def test_stays_on_mac_cannot_be_set_in_the_settings(tmp_path: Path) -> None:
    # Not even to the value the loader would work out itself.
    for name, value in (("frontier", "true"), ("local", "true")):
        at = BOTH.index(f'name = "{name}"\n')
        text = BOTH[:at] + f"stays_on_mac = {value}\n" + BOTH[at:]
        refused(tmp_path, text, r"stays_on_mac is not a field")


def test_an_old_settings_file_is_refused_with_a_message_that_names_the_new_shape(
    tmp_path: Path,
) -> None:
    message = re.escape(
        "the settings now list models under [[models]] and routes under [[routes]]"
    )
    for table in ('[model]\nadapter = "anthropic"\n', "[prices]\noutput = 1\n"):
        refused(tmp_path, table + GOOD, message)


def test_settings_with_no_models_are_refused(tmp_path: Path) -> None:
    at, end = GOOD.index("[[models]]"), GOOD.index("[[routes]]")
    refused(tmp_path, GOOD[:at] + GOOD[end:], r"at least one \[\[models\]\]")


def test_settings_with_no_routes_are_refused(tmp_path: Path) -> None:
    at, end = GOOD.index("[[routes]]"), GOOD.index("[store]")
    refused(tmp_path, GOOD[:at] + GOOD[end:], r"at least one \[\[routes\]\]")


@pytest.mark.parametrize(
    ("good", "wrong", "message"),
    [
        ('name = "frontier"\n', 'name = "Frontier"\n', r"models\[0\]\.name"),
        ('name = "frontier"\n', 'name = "front--ier"\n', r"models\[0\]\.name"),
        ('name = "frontier"\n', f'name = "{"a" * 41}"\n', r"models\[0\]\.name"),
        ('name = "frontier"\n', "name = 1\n", r"models\[0\]\.name"),
        ('adapter = "anthropic"\n', 'adapter = "made-up"\n', r"models\[0\]\.adapter"),
        ('model = "made-up-1"\n', 'model = ""\n', r"models\[0\]\.model"),
        ('model = "made-up-1"\n', f'model = "{"m" * 201}"\n', r"models\[0\]\.model"),
        ('model = "made-up-1"\n', 'model = "made\\tup"\n', r"models\[0\]\.model"),
        ("window = 200_000\n", "window = 0\n", r"models\[0\]\.window"),
        ("window = 200_000\n", 'window = "200000"\n', r"models\[0\]\.window"),
        ("window = 200_000\n", "window = 2_000\n", r"max_output must be below"),
        ("max_output = 2_000\n", "max_output = 0\n", r"models\[0\]\.max_output"),
        ("tool_calls = true\n", 'tool_calls = "yes"\n', r"models\[0\]\.tool_calls"),
        ("cache_hints = 4\n", 'cache_hints = 4\nimages = "yes"\n', r"\.images"),
        ("cache_hints = 4\n", "cache_hints = 5\n", r"models\[0\]\.cache_hints"),
        ("cache_hints = 4\n", "cache_hints = -1\n", r"models\[0\]\.cache_hints"),
        (
            "count_error_permille = 25\n",
            "count_error_permille = 1001\n",
            r"models\[0\]\.count_error_permille",
        ),
        (
            "concurrent_requests = 4\n",
            "concurrent_requests = 0\n",
            r"models\[0\]\.concurrent_requests",
        ),
        (
            "concurrent_requests = 4\n",
            "concurrent_requests = true\n",
            r"models\[0\]\.concurrent_requests",
        ),
        ("concurrent_requests = 4\n", "", r"models\[0\]\.concurrent_requests is miss"),
        ("[models.prices]\n", "[models.costs]\n", r"models\[0\]\.costs is not"),
        ("output = 20_000_000\n", "", r"models\[0\]\.prices"),
        ("output = 20_000_000\n", "output = 20.5\n", r"models\[0\]\.prices"),
    ],
)
def test_a_field_of_an_anthropic_model_that_breaks_its_rule_is_refused(
    tmp_path: Path, good: str, wrong: str, message: str
) -> None:
    assert good in BOTH
    refused(tmp_path, BOTH.replace(good, wrong, 1), message)


def test_the_core_gets_the_label_of_a_model_on_this_mac_only(tmp_path: Path) -> None:
    text = labelled(labelled(BOTH, "frontier", "Made-up Paid"), "local", "Made-up 35B")
    frontier, local = load_config(write(tmp_path, text)).models
    assert frontier.named().label is None
    assert local.named().label == "Made-up 35B"


def test_the_name_you_gave_a_model_never_reaches_the_core(tmp_path: Path) -> None:
    text = BOTH.replace('name = "local"\n', 'name = "local"\nshown_as = "Mine"\n', 1)
    frontier, local = load_config(write(tmp_path, text)).models
    assert (frontier.shown_as, local.shown_as) == (None, "Mine")
    assert "Mine" not in repr(local.named())


def test_a_label_says_how_the_app_shows_a_model(tmp_path: Path) -> None:
    text = labelled(BOTH, "frontier", "Made-up Paid Model")
    frontier, local = load_config(write(tmp_path, text)).models
    assert frontier.label == "Made-up Paid Model"
    assert local.label is None


@pytest.mark.parametrize("key", ["label", "shown_as"])
@pytest.mark.parametrize(
    ("label", "message"),
    [
        ('""', "1 to 60 printable"),
        ('"   "', "not only spaces"),
        (f'"{"x" * 61}"', "1 to 60 printable"),
        ('"two\\nlines"', "1 to 60 printable"),
        ("7", "must be a text"),
    ],
)
def test_a_name_to_show_that_breaks_its_rule_is_refused(
    tmp_path: Path, key: str, label: str, message: str
) -> None:
    text = BOTH.replace('name = "local"\n', f'name = "local"\n{key} = {label}\n', 1)
    refused(tmp_path, text, rf"models\[1\]\.{key} .*{message}")


@pytest.mark.parametrize("provider", ["openai", "google", "openrouter"])
def test_a_model_of_each_other_provider_is_read(tmp_path: Path, provider: str) -> None:
    text = GOOD.replace('adapter = "anthropic"', f'adapter = "{provider}"')
    [entry] = load_config(
        write(tmp_path, text.replace("cache_hints = 4", "cache_hints = 0"))
    ).models
    assert entry.profile.adapter == provider
    assert not entry.profile.stays_on_mac
    assert entry.local is None and entry.prices is not None
    # These providers find what to cache by themselves, so they take no hint.
    refused(tmp_path, text, r"models\[0\]\.cache_hints")
    prices = text.index("[models.prices]")
    placed = text[:prices] + 'base_url = "http://127.0.0.1:9931"\n' + text[prices:]
    refused(tmp_path, placed, f"base_url is not a field of an {provider} model")


def at_account(*, name: str = "deepseek", api: str = "chat_completions") -> str:
    """Give settings whose one model is at an account you added."""
    text = GOOD.replace('adapter = "anthropic"', f'adapter = "{name}"\napi = "{api}"')
    return text.replace("cache_hints = 4", "cache_hints = 0")


def without_prices(text: str) -> str:
    """Take the model's prices out."""
    return text[: text.index("[models.prices]")] + text[text.index("[[routes]]") :]


def test_a_model_at_an_account_you_added_is_read(tmp_path: Path) -> None:
    [entry] = load_config(write(tmp_path, at_account())).models
    assert entry.profile.adapter == "deepseek" and not entry.profile.stays_on_mac
    assert entry.local is None and entry.yours is None
    assert entry.prices is not None and entry.named().prices == entry.prices


def test_a_model_whose_prices_nobody_gave_costs_an_unknown_amount(
    tmp_path: Path,
) -> None:
    [entry] = load_config(write(tmp_path, without_prices(at_account()))).models
    # Prices of 0 would say that it is free.
    assert entry.prices is None and entry.named().prices is None
    needed = without_prices(GOOD)
    refused(tmp_path, needed, r"models\[0\]\.prices is missing")


def test_an_account_you_added_is_named_with_how_it_is_called(tmp_path: Path) -> None:
    text = at_account().replace('api = "chat_completions"\n', "")
    refused(
        tmp_path, text, r"models\[0\]\.adapter must be one of .*an account you added"
    )
    refused(tmp_path, at_account(api="other"), r"models\[0\]\.api must be")
    named = r"models\[0\]\.adapter must be the name of an account"
    refused(tmp_path, at_account(name="Deep-Seek"), named)
    hinted = at_account().replace("cache_hints = 0", "cache_hints = 1")
    refused(tmp_path, hinted, r"models\[0\]\.cache_hints")
    own = GOOD.replace('"anthropic"', '"anthropic"\napi = "chat_completions"')
    refused(tmp_path, own, r"models\[0\]\.api is not a field of an anthropic")


def test_a_field_of_one_adapter_is_refused_on_the_other(tmp_path: Path) -> None:
    anthropic_at = BOTH.index('adapter = "anthropic"\n')
    for field in (
        'base_url = "http://127.0.0.1:9931"',
        f'weights_sha256 = "{ZEROS}"',
        'server = "llama.cpp b12826"',
        'server_dir = "~/lamplighter-models/llama"',
        'count = "llama_cpp"',
        "call_markers = []",
    ):
        text = BOTH[:anthropic_at] + field + "\n" + BOTH[anthropic_at:]
        refused(tmp_path, text, r"models\[0\]\.\w+ is not a field of an anthropic")
    prices = "[models.prices]\noutput = 1\n"
    at = BOTH.index("[[routes]]")
    refused(
        tmp_path,
        BOTH[:at] + prices + BOTH[at:],
        r"models\[1\]\.prices is not a field of an openai_chat",
    )


@pytest.mark.parametrize(
    ("good", "wrong", "message"),
    [
        ('model = "local"\n', 'model = "other"\n', r"models\[1\]\.model must be"),
        ('model = "local"\n', 'model = "default_model"\n', r"models\[1\]\.model"),
        ("cache_hints = 0\n", "cache_hints = 1\n", r"models\[1\]\.cache_hints"),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "http://localhost:9931"',
            r"models\[1\]\.base_url",
        ),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "http://0.0.0.0:9931"',
            r"models\[1\]\.base_url",
        ),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "https://127.0.0.1:9931"',
            r"models\[1\]\.base_url",
        ),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "http://127.0.0.1:09931"',
            r"models\[1\]\.base_url",
        ),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "http://127.0.0.1:65536"',
            r"models\[1\]\.base_url",
        ),
        (
            'base_url = "http://127.0.0.1:9931"',
            'base_url = "http://127.0.0.1:9931/v1"',
            r"models\[1\]\.base_url",
        ),
        (
            f'weights_sha256 = "{ZEROS}"',
            f'weights_sha256 = "{"A" * 64}"',
            r"models\[1\]\.weights_sha256",
        ),
        (
            f'weights_sha256 = "{ZEROS}"',
            f'weights_sha256 = "{"0" * 63}"',
            r"models\[1\]\.weights_sha256",
        ),
        ('server = "llama.cpp b12826"', 'server = "llama.cpp"', r"models\[1\]\.server"),
        (
            'server = "llama.cpp b12826"',
            'server = "ollama 0.9"',
            r"models\[1\]\.server",
        ),
        (
            'server = "llama.cpp b12826"',
            'server = "llama.cpp b1 2"',
            r"models\[1\]\.server",
        ),
        (
            'server_dir = "~/lamplighter-models/llama"',
            'server_dir = "/opt/llama"',
            r"models\[1\]\.server_dir",
        ),
        (
            'server_dir = "~/lamplighter-models/llama"',
            'server_dir = "~/lamplighter-models/"',
            r"models\[1\]\.server_dir",
        ),
        (
            'server_dir = "~/lamplighter-models/llama"',
            'server_dir = "~/lamplighter-models/../bin"',
            r"models\[1\]\.server_dir",
        ),
        ('count = "llama_cpp"', 'count = "vllm"', r"models\[1\]\.count must be"),
        ('count = "llama_cpp"', 'count = "none"', r"models\[1\]\.count must be"),
        (
            'call_markers = ["<tool_call>", "<function="]',
            'call_markers = "<tool_call>"',
            r"models\[1\]\.call_markers",
        ),
        (
            'call_markers = ["<tool_call>", "<function="]',
            'call_markers = ["<tool_call>", ""]',
            r"models\[1\]\.call_markers",
        ),
        (
            'call_markers = ["<tool_call>", "<function="]',
            "call_markers = [1]",
            r"models\[1\]\.call_markers",
        ),
    ],
)
def test_a_field_of_a_local_model_that_breaks_its_rule_is_refused(
    tmp_path: Path, good: str, wrong: str, message: str
) -> None:
    assert good in BOTH
    refused(tmp_path, BOTH.replace(good, wrong, 1), message)


def test_a_local_model_with_no_call_markers_is_accepted(tmp_path: Path) -> None:
    text = BOTH.replace(
        'call_markers = ["<tool_call>", "<function="]', "call_markers = []"
    )
    local = load_config(write(tmp_path, text)).models[1].local
    assert local is not None and local.call_markers == ()


CALL_MARKERS = 'call_markers = ["<tool_call>", "<function="]'


def with_cap(text: str, cap: str) -> str:
    return text.replace(CALL_MARKERS, f"{CALL_MARKERS}\nthinking_cap = {cap}", 1)


def with_levels(*lines: str) -> str:
    """Give both models, the hosted one with these lines more."""
    hints = "cache_hints = 4"
    return BOTH.replace(hints, "\n".join((hints, *lines)), 1)


def test_how_hard_a_model_can_think_is_read(tmp_path: Path) -> None:
    text = with_levels('efforts = ["low", "high"]', 'usual_effort = "high"')
    hosted, local = load_config(write(tmp_path, text)).models
    assert (hosted.profile.efforts, hosted.profile.usual_effort) == (
        ("low", "high"),
        "high",
    )
    assert (local.profile.efforts, local.profile.usual_effort) == ((), None)


@pytest.mark.parametrize(
    "lines",
    [
        ('efforts = "high"',),
        ("efforts = []",),
        ('efforts = ["high"]',),
        ('efforts = ["high", "low"]',),
        ('efforts = ["low", "low"]',),
        ('efforts = ["low", "made-up"]',),
        ('usual_effort = "low"',),
        ('efforts = ["low", "high"]', 'usual_effort = "medium"'),
    ],
)
def test_levels_that_break_a_rule_are_refused(
    tmp_path: Path, lines: tuple[str, ...]
) -> None:
    refused(
        tmp_path, with_levels(*lines), r"models\[0\]\.(usual_effort|efforts) must be"
    )


def test_a_thinking_cap_on_llama_cpp_is_read(tmp_path: Path) -> None:
    local = load_config(write(tmp_path, with_cap(BOTH, "8_192"))).models[1].local
    assert local is not None and local.thinking_cap == 8192


@pytest.mark.parametrize(
    ("cap", "message"),
    [
        ("0", r"models\[1\]\.thinking_cap"),
        ('"8192"', r"models\[1\]\.thinking_cap"),
        # The reply's limit is 16,000, and the answer needs room after it.
        ("16_000", r"models\[1\]\.thinking_cap must be below"),
    ],
)
def test_a_thinking_cap_that_breaks_its_rule_is_refused(
    tmp_path: Path, cap: str, message: str
) -> None:
    refused(tmp_path, with_cap(BOTH, cap), message)


@pytest.mark.parametrize(
    ("server", "count", "model"),
    [
        ("vllm-metal v0.34.0", "vllm", "local"),
        ("mlx-lm 0.32.2", "none", "default_model"),
    ],
)
def test_a_thinking_cap_on_another_server_is_refused(
    tmp_path: Path, server: str, count: str, model: str
) -> None:
    text = (
        with_cap(BOTH, "8_192")
        .replace('server = "llama.cpp b12826"', f'server = "{server}"')
        .replace('count = "llama_cpp"', f'count = "{count}"')
        .replace('model = "local"\n', f'model = "{model}"\n')
    )
    refused(tmp_path, text, r"thinking_cap is taken only by llama\.cpp")


def test_a_thinking_cap_on_an_anthropic_model_is_refused(tmp_path: Path) -> None:
    at = BOTH.index('name = "frontier"\n')
    text = BOTH[:at] + "thinking_cap = 8_192\n" + BOTH[at:]
    refused(tmp_path, text, r"thinking_cap is not a field of an anthropic model")


def test_each_server_takes_its_own_count_and_mlx_lm_its_one_model_name(
    tmp_path: Path,
) -> None:
    for server, count, model in (
        ("vllm-metal v0.34.0", "vllm", "local"),
        ("mlx-lm 0.32.2", "none", "default_model"),
    ):
        text = (
            BOTH.replace('server = "llama.cpp b12826"', f'server = "{server}"')
            .replace('count = "llama_cpp"', f'count = "{count}"')
            .replace('model = "local"\n', f'model = "{model}"\n')
        )
        local = load_config(write(tmp_path, text)).models[1]
        assert local.local is not None
        assert (local.local.server, local.local.count) == (server, count)
        assert local.profile.model == model


def test_a_local_address_is_kept_without_its_last_slash(tmp_path: Path) -> None:
    text = BOTH.replace(
        'base_url = "http://127.0.0.1:9931"', 'base_url = "http://127.0.0.1:9931/"'
    )
    local = load_config(write(tmp_path, text)).models[1].local
    assert local is not None and local.base_url == "http://127.0.0.1:9931"


def test_two_models_with_one_name_are_refused(tmp_path: Path) -> None:
    text = BOTH.replace('name = "local"', 'name = "frontier"').replace(
        'model = "local"\n', 'model = "frontier"\n'
    )
    refused(tmp_path, text, r"two \[\[models\]\] tables have the name 'frontier'")


def test_two_routes_with_one_id_are_refused(tmp_path: Path) -> None:
    text = BOTH.replace('id = "private"', 'id = "default"')
    refused(tmp_path, text, r"two \[\[routes\]\] tables have the id 'default'")


@pytest.mark.parametrize(
    ("good", "wrong", "message"),
    [
        ('id = "default"', 'id = "Default"', r"routes\[1\]\.id"),
        ('id = "default"', "id = 3", r"routes\[1\]\.id"),
        ('when = "always"', 'when = "sometimes"', r"routes\[1\]\.when"),
        ('models = ["frontier"]', "models = []", r"routes\[1\]\.models"),
        ('models = ["frontier"]', 'models = "frontier"', r"routes\[1\]\.models"),
        ('models = ["frontier"]', "models = [1]", r"routes\[1\]\.models"),
        (
            'models = ["frontier"]',
            'models = ["frontier", "frontier"]',
            r"routes\[1\]\.models names one model twice",
        ),
        ('when = "always"', 'when = "always"\nweight = 1', r"routes\[1\] needs"),
    ],
)
def test_a_route_field_that_breaks_its_rule_is_refused(
    tmp_path: Path, good: str, wrong: str, message: str
) -> None:
    assert good in BOTH
    refused(tmp_path, BOTH.replace(good, wrong, 1), message)


def test_a_route_that_names_a_model_not_listed_is_refused(tmp_path: Path) -> None:
    text = BOTH.replace('models = ["frontier"]', 'models = ["frontier", "other"]')
    refused(tmp_path, text, r"routes 'default' names 'other', which no")


def test_a_table_whose_last_route_is_not_the_default_is_refused(
    tmp_path: Path,
) -> None:
    # The contract: a rule table with no default rule is rejected.
    text = BOTH.replace('when = "always"', 'when = "private"')
    refused(tmp_path, text, r'the last route must have when = "always"')


def test_a_default_route_that_is_not_last_is_refused(tmp_path: Path) -> None:
    text = BOTH + '\n[[routes]]\nid = "later"\nwhen = "always"\nmodels = ["local"]\n'
    refused(tmp_path, text, r'only the last route may have when = "always"')


def test_two_private_routes_are_refused(tmp_path: Path) -> None:
    second = PRIVATE_ROUTE.replace('id = "private"', 'id = "private-two"')
    at = BOTH.index('[[routes]]\nid = "default"')
    text = BOTH[:at] + second.lstrip() + "\n" + BOTH[at:]
    refused(tmp_path, text, r'only one route may have when = "private"')


def test_a_private_route_with_no_model_on_this_mac_is_refused(tmp_path: Path) -> None:
    text = BOTH.replace(
        'when = "private"\nmodels = ["local"]',
        'when = "private"\nmodels = ["frontier"]',
    ).replace('models = ["frontier"]\n\n[store]', 'models = ["local"]\n\n[store]')
    refused(
        tmp_path, text, r"routes 'private' is for work kept on this Mac and names no"
    )


def test_a_private_route_that_also_names_the_frontier_model_is_accepted(
    tmp_path: Path,
) -> None:
    # The veto, not the loader, keeps a private run off the frontier model.
    text = BOTH.replace('models = ["local"]', 'models = ["frontier", "local"]')
    routes = load_config(write(tmp_path, text)).routes
    assert routes[0].models == ("frontier", "local")


def test_a_table_with_no_private_route_is_accepted(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, GOOD))
    assert [route.when for route in config.routes] == ["always"]


def test_a_model_that_takes_no_tool_calls_is_refused_in_any_ladder(
    tmp_path: Path,
) -> None:
    text = BOTH.replace(
        "tool_calls = true\ncache_hints = 0", "tool_calls = false\ncache_hints = 0"
    )
    refused(tmp_path, text, r"names 'local', which takes no tool calls")


def test_an_output_limit_above_one_models_own_is_accepted(tmp_path: Path) -> None:
    # Each call asks for the cap or its model's own most, whichever is less.
    text = BOTH.replace("max_output = 16_000", "max_output = 900")
    assert load_config(write(tmp_path, text)).run.model_max_output == 1_000


def test_an_output_limit_above_every_models_own_is_refused(tmp_path: Path) -> None:
    text = BOTH.replace("model_max_output = 1_000", "model_max_output = 16_001")
    refused(
        tmp_path,
        text,
        r"run.model_max_output is 16001, above the largest max_output of any"
        r" model, 16000",
    )


def test_a_model_no_route_names_is_kept_and_no_route_asks_it(tmp_path: Path) -> None:
    at = GOOD.index("[[routes]]")
    text = GOOD[:at] + LOCAL.lstrip() + "\n" + GOOD[at:]
    config = load_config(write(tmp_path, text))
    assert [entry.name for entry in config.models] == ["frontier", "local"]
    assert [route.models for route in config.routes] == [("frontier",)]


@pytest.mark.parametrize("field", ["base_url", "server_dir"])
def test_a_local_entry_without_its_place_is_refused_in_the_settings(
    tmp_path: Path, field: str
) -> None:
    line = next(line for line in LOCAL.splitlines() if line.startswith(field))
    refused(
        tmp_path, BOTH.replace(line + "\n", ""), rf"models\[1\]\.{field} is missing"
    )


def test_a_stored_configs_models_are_read_without_where_a_server_is(
    tmp_path: Path,
) -> None:
    config = load_config(write(tmp_path, BOTH))
    local = next(entry for entry in config.models if entry.local is not None)
    assert local.local is not None
    table = tomllib.loads(LOCAL)["models"][0]
    behaviour = {k: v for k, v in table.items() if k not in PLACE}
    (read,) = read_model_behaviour([behaviour])
    assert read.profile == local.profile
    assert read.local == dataclasses.replace(local.local, base_url="", server_dir="")
    with pytest.raises(ValueError, match=r"models\[0\]\.base_url says where a server"):
        read_model_behaviour([table])


WEIGHTS = """weights_dir = "~/lamplighter-models/weights/made-up"
weights_from = { repo = "made-up/made-up-GGUF", revision = "%s", files = ["m.gguf"] }
""" % ("b" * 40)


def with_weights(text: str) -> str:
    return text.replace(
        'server_dir = "~/lamplighter-models/llama"\n',
        'server_dir = "~/lamplighter-models/llama"\n' + WEIGHTS,
        1,
    )


def test_a_local_entry_may_say_where_its_weights_come_from(tmp_path: Path) -> None:
    local = load_config(write(tmp_path, with_weights(BOTH))).models[1].local
    assert local is not None
    assert local.weights == WeightsSource(
        "made-up/made-up-GGUF",
        "b" * 40,
        ("m.gguf",),
        "~/lamplighter-models/weights/made-up",
    )
    without = load_config(write(tmp_path, BOTH)).models[1].local
    assert without is not None and without.weights is None


def test_the_weights_fields_are_refused_on_a_hosted_model(tmp_path: Path) -> None:
    at = BOTH.index('name = "frontier"\n')
    text = BOTH[:at] + WEIGHTS + BOTH[at:]
    refused(tmp_path, text, r"models\[0\]\.weights_dir is not a field of an anthropic")


def test_a_stored_configs_models_are_read_without_where_the_weights_are() -> None:
    table = tomllib.loads(with_weights(LOCAL))["models"][0]
    behaviour = {k: v for k, v in table.items() if k not in PLACE}
    with pytest.raises(
        ValueError, match=r"models\[0\]\.weights_dir says where a server is"
    ):
        read_model_behaviour([behaviour])
