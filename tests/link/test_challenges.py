"""Open challenges: made for one act and one state, used once, gone in time."""

from datetime import timedelta

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.core.link.challenges import LIFETIME, ChallengeAsk, Challenges
from lamplighter.core.link.request_hash import request_hash
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import Challenge, MarkedText
from tests.fake_clock import START, FakeClock

LINE = MarkedText(text="The mode goes to auto.", source="harness", unseen=(), cut=False)
PRESS = ChallengeAsk(level="press", why=None, statement=(LINE,), accepts=())
STRONG = ChallengeAsk(
    level="strong", why="adds_power", statement=(LINE,), accepts=("presence",)
)


def _open(ask: ChallengeAsk = PRESS) -> tuple[Challenges, FakeClock, Challenge]:
    clock = FakeClock()
    challenges = Challenges(clock, CountingIds("ch"))
    return challenges, clock, challenges.make(ask, "session.set_mode", "args", "st-1")


def _refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found


def test_a_challenge_says_what_it_was_asked_to_and_runs_out_in_two_minutes() -> None:
    _, clock, challenge = _open(STRONG)
    assert challenge.id == "ch-0001"
    assert (challenge.level, challenge.why) == ("strong", "adds_power")
    assert challenge.statement == (LINE,)
    assert challenge.accepts == ("presence",)
    assert challenge.sign is None
    assert challenge.expires_at == "2026-11-26T07:37:12.345Z"
    assert timedelta(seconds=120) == LIFETIME
    assert clock.now() == START


def test_the_text_to_sign_names_the_challenge_the_act_its_arguments_and_the_end() -> (
    None
):
    signed = ChallengeAsk(
        level="strong", why="adds_power", statement=(LINE,), accepts=("signature",)
    )
    _, _, challenge = _open(signed)
    assert challenge.sign == (
        "Lamplighter confirmation\n"
        "ch-0001\nsession.set_mode\nargs\n2026-11-26T07:37:12.345Z"
    )


def test_a_confirmation_of_the_same_act_and_state_is_taken() -> None:
    challenges, _, challenge = _open()
    assert challenges.check(challenge.id, "args", "st-1") == challenge


def test_a_challenge_is_open_until_used_and_then_answers_nothing() -> None:
    challenges, _, challenge = _open()
    # A check alone does not use it: a refusal after the check, such as a
    # proof that is not good, leaves it for the owner to try again.
    assert challenges.check(challenge.id, "args", "st-1") == challenge
    challenges.use(challenge.id)
    _refused(challenges.check(challenge.id, "args", "st-1"), "challenge_gone")


def test_a_challenge_past_its_time_is_gone() -> None:
    challenges, clock, challenge = _open()
    clock.seconds += LIFETIME.total_seconds() - 0.001
    assert challenges.check(challenge.id, "args", "st-1") == challenge
    clock.seconds += 0.001
    _refused(challenges.check(challenge.id, "args", "st-1"), "challenge_gone")


def test_setting_the_mac_s_time_back_keeps_no_challenge_open_longer() -> None:
    challenges, clock, challenge = _open()
    clock.wall -= timedelta(hours=1)
    clock.seconds += LIFETIME.total_seconds()
    _refused(challenges.check(challenge.id, "args", "st-1"), "challenge_gone")


def test_a_challenge_never_made_is_gone() -> None:
    challenges, _, _ = _open()
    _refused(challenges.check("ch-made-up", "args", "st-1"), "challenge_gone")


def test_a_challenge_made_for_other_arguments_is_a_bad_request_and_is_dropped() -> None:
    challenges, _, challenge = _open()
    _refused(challenges.check(challenge.id, "other args", "st-1"), "bad_request")
    _refused(challenges.check(challenge.id, "args", "st-1"), "challenge_gone")


def test_a_confirmation_of_one_act_naming_another_act_s_challenge_is_bad() -> None:
    challenges, _, challenge = _open()
    other_act = request_hash("session.rename", {"session": "s-1"})
    _refused(challenges.check(challenge.id, other_act, "st-1"), "bad_request")


def test_other_arguments_are_named_before_another_state() -> None:
    challenges, _, challenge = _open()
    _refused(challenges.check(challenge.id, "other args", "st-2"), "bad_request")


def test_a_challenge_made_for_another_state_is_gone_and_is_dropped() -> None:
    challenges, _, challenge = _open()
    _refused(challenges.check(challenge.id, "args", "st-2"), "challenge_gone")
    _refused(challenges.check(challenge.id, "args", "st-1"), "challenge_gone")


def test_each_challenge_answers_only_itself() -> None:
    challenges, _, first = _open()
    second = challenges.make(PRESS, "session.set_mode", "args", "st-1")
    challenges.use(first.id)
    assert challenges.check(second.id, "args", "st-1") == second
