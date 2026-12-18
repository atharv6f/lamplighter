"""The examples here are pinned. A change to a formula would orphan saved rows."""

import hashlib
import re

from lamplighter.ports import (
    approval_code,
    automatic_answer_id,
    canonical_json,
    closed_answer_out_id,
    closed_out_id,
    deleted_notice_id,
    effect_key,
    event_id_for,
    inbound_event_id,
    job_notice_out_id,
    not_run_out_id,
    not_taken_out_id,
    notice_out_id,
    out_id_for,
    phone_copy_out_id,
    saved_json,
    service_session_id,
    session_workspace_id,
    side_log_id,
    span_id_for,
    trace_id_for,
    turned_away_out_id,
)


def test_an_event_id_is_worked_out_from_the_session_and_the_seq() -> None:
    assert event_id_for("sess_a", 3) == (
        "7cd2f7a979b5ed4be72a147582134257af2fbb2b80e738b5070b9bf29a570c6d"
    )


def test_a_user_message_id_is_worked_out_from_the_channel_and_its_own_id() -> None:
    assert inbound_event_id("telegram", "8812") == (
        "4fe4741d8507af924e88a6278fb55d33a63e0003ac1c2a4fa91bc0e9d1e2070f"
    )


def test_text_outside_ascii_is_hashed_as_itself() -> None:
    assert inbound_event_id("terminal", "café-7") == (
        "80a80829719c66ce85ccb1e04b0d5e73ff50f9110363b5918854435ac6b00c0f"
    )


def test_an_effect_key_is_worked_out_from_the_call_and_its_attempt() -> None:
    assert effect_key("sess_a", 41, 0, 0) == (
        "9350ce5076ff77bdd17f0709a47c2cfb0b0ee6a3bc95859d764e694e23ea0aa3"
    )


def test_a_second_attempt_of_one_call_has_its_own_key() -> None:
    assert effect_key("sess_a", 41, 0, 1) != effect_key("sess_a", 41, 0, 0)


def test_two_kinds_of_id_from_the_same_values_never_meet() -> None:
    assert event_id_for("telegram", 8812) != inbound_event_id("telegram", "8812")


def test_the_action_hash_example_follows_from_its_formula() -> None:
    # The function arrives with its first caller. Its formula is fixed now, so
    # the example that every later caller relies on is pinned from day one.
    args = saved_json({"path": "notes.txt", "text": "tea"})
    listed = canonical_json(["action", "write_file", args, "file:notes.txt"])
    assert hashlib.sha256(listed.encode()).hexdigest() == (
        "92511298e90d8b74249f007ad92457d731c9b26ccec4e0d3c8d76ea98ce5491c"
    )


def test_an_outbound_id_is_worked_out_from_the_session_and_the_seq() -> None:
    assert out_id_for("demo-session", 12) == (
        "9131f9196d24c6b60400011912c7ea9b0d0c4d966a4b0c60ff33d9f42ed17e2a"
    )


def test_a_closing_notice_id_is_worked_out_from_the_question() -> None:
    assert closed_out_id("demo-session", 12) == (
        "bc423cea0af853b108b16c204b59eb384fa98eb0de618a42345db5091243583f"
    )
    # The question and its closing never share a row.
    assert closed_out_id("demo-session", 12) != out_id_for("demo-session", 12)


def test_the_automatic_answer_id_is_worked_out_from_the_question_alone() -> None:
    assert automatic_answer_id("made-up-approval") == (
        "23cb0b0d23e45f922f1b18b724121ffd36581724491bbbf00a4d14aaff3d38b6"
    )
    assert automatic_answer_id("made-up-approval") != inbound_event_id(
        "bench", "made-up-approval"
    )


def test_a_trace_id_is_worked_out_from_the_layout_the_session_and_the_run() -> None:
    assert trace_id_for(1, "sess_a", "run_a") == "0e9989490d36bd20896dd8df2ee81290"


def test_a_span_id_is_worked_out_from_the_layout_the_run_the_role_and_the_event() -> (
    None
):
    assert span_id_for(1, "run_a", "model", event_id_for("sess_a", 4)) == (
        "92f368cbf10f553c"
    )


def test_the_ids_are_lowercase_hex_of_the_lengths_the_wire_format_takes() -> None:
    trace = trace_id_for(1, "sess_a", "run_a")
    span = span_id_for(1, "run_a", "run", event_id_for("sess_a", 2))
    assert re.fullmatch("[0-9a-f]{32}", trace)
    assert re.fullmatch("[0-9a-f]{16}", span)


def test_a_step_and_its_model_call_are_made_from_one_event_and_differ() -> None:
    request = event_id_for("sess_a", 4)
    assert span_id_for(1, "run_a", "step", request) != span_id_for(
        1, "run_a", "model", request
    )


def test_a_new_layout_number_changes_every_id() -> None:
    event = event_id_for("sess_a", 4)
    assert trace_id_for(2, "sess_a", "run_a") != trace_id_for(1, "sess_a", "run_a")
    for role in ("run", "step", "model", "tool"):
        assert span_id_for(2, "run_a", role, event) != span_id_for(
            1, "run_a", role, event
        )


def test_two_runs_whose_events_share_their_ids_share_no_span_id() -> None:
    # A session deleted and started again under its id gives its events the
    # old ids. Its runs have new ids, so no span id comes back.
    for seq in range(1, 20):
        event = event_id_for("sess_a", seq)
        for role in ("run", "step", "model", "tool"):
            assert span_id_for(1, "run_new", role, event) != span_id_for(
                1, "run_old", role, event
            )


def test_two_sessions_with_one_run_id_have_two_traces() -> None:
    assert trace_id_for(1, "sess_a", "run_a") != trace_id_for(1, "sess_b", "run_a")


def test_the_two_span_formulas_are_the_first_hex_of_a_sha256_of_their_list() -> None:
    event = event_id_for("sess_a", 4)
    trace = canonical_json(["trace", 1, "sess_a", "run_a"])
    span = canonical_json(["span", 1, "run_a", "tool", event])
    assert (
        trace_id_for(1, "sess_a", "run_a")
        == (hashlib.sha256(trace.encode()).hexdigest()[:32])
    )
    assert (
        span_id_for(1, "run_a", "tool", event)
        == (hashlib.sha256(span.encode()).hexdigest()[:16])
    )


def test_an_approval_code_is_four_digits_worked_out_from_the_id() -> None:
    assert approval_code("0123456789abcdef") == "1126"
    codes = {approval_code(f"{place:016x}") for place in range(200)}
    assert all(len(code) == 4 and code.isascii() and code.isdigit() for code in codes)
    assert len(codes) > 150


def test_a_job_s_notice_id_is_worked_out_from_its_session_occurrence_and_reason() -> (
    None
):
    key = "notes@2026-11-26T07:40:00Z"
    down = "local_model_down"
    assert job_notice_out_id("demo-session", key, down) == (
        "b623fa226e21634eb4e925dcf8efa0cbbd2c6bf1eb194b89a0aeb4f33122484f"
    )
    # Each occurrence of one session has its own notice.
    later = "notes@2026-11-26T07:45:00Z"
    assert job_notice_out_id("demo-session", key, down) != job_notice_out_id(
        "demo-session", later, down
    )
    # Each reason too, so the id alone says why a job was not run.
    assert job_notice_out_id("demo-session", key, down) != job_notice_out_id(
        "demo-session", key, "sign_in_needed"
    )


def test_a_not_taken_notice_id_is_worked_out_from_the_used_up_message() -> None:
    assert not_taken_out_id("demo-session", "e" * 64, "Use the buttons.") == (
        "c26bbfd68980ef546e1d2b14d706cdd0053a99947e7c944b3328e21979702134"
    )
    # Other words for the same message are another notice.
    assert not_taken_out_id("demo-session", "e" * 64, "Other words.") != (
        not_taken_out_id("demo-session", "e" * 64, "Use the buttons.")
    )


def test_a_closed_answer_notice_id_is_worked_out_from_the_press() -> None:
    assert closed_answer_out_id("telegram", "p:42") == (
        "8a9c673cc19d68e5bff0afc426688f1ac89983e029168bec0bddbd6b87c707d2"
    )


def test_a_session_s_copy_is_named_from_the_session_as_a_workspace_id() -> None:
    assert session_workspace_id("sess_a") == "wc91cf96a0fd7c857"
    assert re.fullmatch(r"w[0-9a-f]{16}", session_workspace_id("sess_b"))
    assert session_workspace_id("sess_b") != session_workspace_id("sess_a")


def test_a_turned_away_notice_is_named_from_its_session_and_message() -> None:
    assert turned_away_out_id("sess_a", "telegram", "m:1:2") == (
        "9af64c944e8df5228c0ac4d78ec262eaafc996449aedc6b652c15b3ad3f930af"
    )
    assert turned_away_out_id("sess_a", "telegram", "m:1:3") != (
        turned_away_out_id("sess_a", "telegram", "m:1:2")
    )


def test_a_not_run_notice_is_named_from_its_session_and_message() -> None:
    assert not_run_out_id("sess_a", "telegram", "m:1:2") == (
        "2ee4da44016fea3ff65c2149324b94002ee648cc738e65fdb2788f2c3e85e2f5"
    )
    assert not_run_out_id("sess_a", "telegram", "m:1:3") != (
        not_run_out_id("sess_a", "telegram", "m:1:2")
    )
    # Its own kind, so it never takes the place of a turned-away notice.
    assert not_run_out_id("sess_a", "telegram", "m:1:2") != (
        turned_away_out_id("sess_a", "telegram", "m:1:2")
    )


def test_a_side_log_is_worked_out_from_its_session() -> None:
    assert side_log_id("sess_a") == (
        "39f3e0977f1b177574673d2f0ab78845071d6f133cfbf6fbd3060f6ef187ed6f"
    )
    # A plain SHA-256 of the kind and the session, so any reader can find it.
    assert side_log_id("sess_a") == hashlib.sha256(b'["side_log","sess_a"]').hexdigest()
    assert side_log_id("sess_b") != side_log_id("sess_a")


def test_the_service_s_own_session_is_one_fixed_id() -> None:
    assert service_session_id() == (
        "bafa0b320717eebfee82f1b17997a996d57d9eb187a31b6bb87991e32fa9c27b"
    )


def test_a_deleted_session_s_notice_is_worked_out_from_the_session_and_export() -> None:
    assert deleted_notice_id("sess_a", "/out/a") == (
        "9831d15c295a8038182b9d9970a69b8e63b407ddf7383c1b6142f9f3aeab63da"
    )
    assert deleted_notice_id("sess_a", "/out/a") != deleted_notice_id(
        "sess_a", "/out/b"
    )
    assert deleted_notice_id("sess_a", "/out/a") != side_log_id("sess_a")


def test_a_notice_s_rows_are_worked_out_from_the_notice() -> None:
    assert notice_out_id("n1") == (
        "6ab7aeaefb270da7f173751ad22a4b392362d31735292ce6fb2cd7be76042d93"
    )
    assert phone_copy_out_id("o" * 64) == (
        "3490d358fd25caef152c89b1df92350815d946ae0afc48fcab4d48f53d91914b"
    )
    assert phone_copy_out_id(notice_out_id("n1")) != notice_out_id("n1")
