// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// One reason a call may be refused.
public struct ReasonRow: Sendable, Equatable {
    /// Its name, as a refusal's `reason` gives it.
    public let name: String
    /// What kind of failure it is.
    public let kind: FailureKind
    /// Whether any call may give it, whether or not the call lists it.
    public let anyCall: Bool
}

/// Every reason, in the contract's order.
public let reasonRows: [ReasonRow] = [
    ReasonRow(name: "bad_change", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "look_up_failed", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "no_model", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "bad_image", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "bad_file", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "not_settled", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "session_gone", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "already_running", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "phone_not_paired", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "not_in_safe_mode", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "no_such_repo", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_github_name", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "copy_problem", kind: FailureKind.fatal, anyCall: false),
    ReasonRow(name: "copy_held", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "name_differs", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_trial_copy", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "loop_limit", kind: FailureKind.denied, anyCall: false),
    ReasonRow(name: "another_in_rollout", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "stage_not_done", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "bad_draft", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "job_running", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "bad_job", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "check_not_ready", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "already_labelled", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "not_anchored", kind: FailureKind.denied, anyCall: false),
    ReasonRow(name: "version_not_spoken", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "already_watching", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "bad_fact", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_local_model", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "hugging_face_down", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "failed_try", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_token", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "not_open", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "proof_needed", kind: FailureKind.needsUser, anyCall: false),
    ReasonRow(name: "changes_do_not_fit", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_account", kind: FailureKind.needsUser, anyCall: false),
    ReasonRow(name: "all_kept_here", kind: FailureKind.needsUser, anyCall: false),
    ReasonRow(name: "not_brought_back", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "confirmation_needed", kind: FailureKind.needsUser, anyCall: true),
    ReasonRow(name: "proof_refused", kind: FailureKind.denied, anyCall: true),
    ReasonRow(name: "challenge_gone", kind: FailureKind.conflict, anyCall: true),
    ReasonRow(name: "changed_since_shown", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "name_taken", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "safe_mode", kind: FailureKind.unavailable, anyCall: true),
    ReasonRow(name: "read_only_reader", kind: FailureKind.unavailable, anyCall: true),
    ReasonRow(name: "not_ready", kind: FailureKind.unavailable, anyCall: true),
    ReasonRow(name: "work_going_on", kind: FailureKind.unavailable, anyCall: true),
    ReasonRow(name: "service_fault", kind: FailureKind.fatal, anyCall: true),
    ReasonRow(name: "no_such", kind: FailureKind.invalidInput, anyCall: true),
    ReasonRow(name: "not_offered", kind: FailureKind.invalidInput, anyCall: true),
    ReasonRow(name: "bad_request", kind: FailureKind.invalidInput, anyCall: true),
    ReasonRow(name: "too_large", kind: FailureKind.tooLarge, anyCall: true),
    ReasonRow(name: "goes_out", kind: FailureKind.denied, anyCall: false),
    ReasonRow(name: "fixed_rule", kind: FailureKind.denied, anyCall: true),
    ReasonRow(name: "same_request_differs", kind: FailureKind.conflict, anyCall: true),
    ReasonRow(name: "local_model_down", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "cap_reached", kind: FailureKind.denied, anyCall: false),
    ReasonRow(name: "run_open", kind: FailureKind.conflict, anyCall: false),
    ReasonRow(name: "bad_setting", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_key", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "not_worked_out", kind: FailureKind.unavailable, anyCall: false),
    ReasonRow(name: "bad_skill", kind: FailureKind.invalidInput, anyCall: false),
    ReasonRow(name: "no_skill_there", kind: FailureKind.invalidInput, anyCall: false),
]
