// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// One capability: a named group of calls a service says it offers.
public struct CapabilityRow: Sendable, Equatable {
    /// Its name, as `link.hello` lists it.
    public let name: String
    /// Its calls.
    public let calls: [String]
    /// The capabilities a service lists before this one.
    public let after: [String]
}

/// Every capability, in the contract's order.
public let capabilityRows: [CapabilityRow] = [
    CapabilityRow(name: "artifacts", calls: ["artifact.get", "artifact.change", "artifact.look", "artifact.look_up", "artifact.update_now", "artifact.comments", "session.comments", "artifact.comment", "artifact.comment_reply", "artifact.comment_keep", "artifact.comment_undo", "artifact.comment_delete", "artifact.all", "artifact.list", "artifact.of_chat", "artifact.versions", "artifact.go_back", "artifact.rename", "artifact.delete", "document.type", "page.rows", "page.save", "page.broke", "page.behind", "artifact.send", "artifact.sends", "artifact.sent_file", "sheet.values", "sheet.behind", "sheet.choices", "artifact.file"], after: ["sessions"]),
    CapabilityRow(name: "notices", calls: ["notice.list"], after: ["watch"]),
    CapabilityRow(name: "sessions", calls: ["session.list", "session.get", "session.timeline", "session.start", "session.send", "session.decline_offer", "session.stop", "session.waiting", "question.answer", "question.with_changes", "question.history", "run.get", "run.mark_seen", "run.again"], after: ["watch"]),
    CapabilityRow(name: "images", calls: ["image.add"], after: ["sessions", "run_record"]),
    CapabilityRow(name: "files", calls: ["file.add", "artifact.came_back", "artifact.settle"], after: ["sessions", "run_record"]),
    CapabilityRow(name: "reply_place", calls: ["session.move"], after: ["sessions"]),
    CapabilityRow(name: "manage_sessions", calls: ["session.rename", "session.file", "session.export", "session.delete", "search.find"], after: ["sessions"]),
    CapabilityRow(name: "modes", calls: ["session.set_mode"], after: ["sessions"]),
    CapabilityRow(name: "chat_model", calls: ["session.set_model", "session.set_answering"], after: ["sessions", "models"]),
    CapabilityRow(name: "safe_mode_messages", calls: ["session.take_back", "service.resume"], after: ["sessions"]),
    CapabilityRow(name: "coding", calls: ["code.start", "code.review", "code.carry_on", "copy.list", "copy.changes", "copy.discard", "repo.list"], after: ["sessions"]),
    CapabilityRow(name: "connectors", calls: ["connector.list", "connector.get", "connector.add", "connector.approve", "connector.set_answers", "connector.change", "connector.check", "connector.sign_out", "connector.remove", "job.use_account"], after: ["sessions"]),
    CapabilityRow(name: "sites", calls: ["site.list", "site.sign_out", "site.took_sign_in"], after: ["sessions"]),
    CapabilityRow(name: "deleted", calls: ["deleted.list", "deleted.bring_back", "deleted.empty"], after: ["sessions"]),
    CapabilityRow(name: "developer", calls: ["record.events", "record.sent", "record.decisions", "record.trace", "session.trace", "record.day", "machinery.get"], after: ["run_record"]),
    CapabilityRow(name: "reruns", calls: ["record.compare", "record.first_failure", "rerun.ask_again", "rerun.from_step"], after: ["developer", "operations", "rehearsal"]),
    CapabilityRow(name: "self_tests", calls: ["selftest.kill", "selftest.points", "selftest.part"], after: ["developer", "operations"]),
    CapabilityRow(name: "disk_folders", calls: ["disk_folder.list", "disk_folder.close"], after: ["sessions"]),
    CapabilityRow(name: "folders", calls: ["folder.list", "folder.create", "folder.rename", "folder.remove"], after: ["sessions"]),
    CapabilityRow(name: "improvement", calls: ["candidate.list", "candidate.get", "candidate.try", "candidate.promote", "candidate.withdraw", "improvement.get", "improvement.go_back", "improvement.set"], after: ["sessions", "notices"]),
    CapabilityRow(name: "configs", calls: ["config.list", "config.diff", "config.use_draft"], after: ["sessions"]),
    CapabilityRow(name: "experiments", calls: ["experiment.list", "experiment.get"], after: ["sessions"]),
    CapabilityRow(name: "jobs", calls: ["activity.board", "job.list", "job.get", "job.newest", "job.runs", "job.day", "job.use", "job.run_now", "job.skip", "job.go_without", "job.pause", "job.end", "job.keep_on", "job.use_model", "job.put_back", "job.arrange", "job.untell", "job.resume", "job.watch_again"], after: ["sessions"]),
    CapabilityRow(name: "job_edit", calls: ["job.remove", "job.draft", "job.save", "job.discard_draft"], after: ["jobs", "operations"]),
    CapabilityRow(name: "checks", calls: ["check.get", "check.try"], after: ["jobs", "operations"]),
    CapabilityRow(name: "audit", calls: ["audit.sample", "audit.label"], after: ["sessions"]),
    CapabilityRow(name: "rehearsal", calls: ["job.rehearse"], after: ["jobs", "operations"]),
    CapabilityRow(name: "signed_confirmation", calls: ["key.list", "key.offer", "key.enroll", "key.took"], after: ["sessions", "protections"]),
    CapabilityRow(name: "secrets", calls: ["secret.list", "secret.took", "secret.scan"], after: ["link"]),
    CapabilityRow(name: "link", calls: ["link.hello", "status.get"], after: []),
    CapabilityRow(name: "watch", calls: ["delivery.shown", "attention.list", "attention.put_off", "attention.bring_back", "watch.open", "watch.close"], after: ["link"]),
    CapabilityRow(name: "operations", calls: ["operation.list", "operation.get", "operation.cancel"], after: ["watch"]),
    CapabilityRow(name: "links", calls: ["link.find", "link.list", "artifact.links"], after: ["sessions", "manage_sessions", "memory", "artifacts"]),
    CapabilityRow(name: "memory", calls: ["memory.list", "memory.get", "memory.add", "memory.decide", "memory.confirm", "memory.use_in_every_chat", "memory.forget", "memory.bring_back"], after: ["sessions"]),
    CapabilityRow(name: "memory_test", calls: ["memory.test", "memory.test_last"], after: ["memory", "operations"]),
    CapabilityRow(name: "models", calls: ["model.list", "model.choose", "model.assign", "model.on_apps", "model.assign_from_app", "model.providers", "model.other_providers", "model.assign_from_provider", "model.suggest", "model.search", "model.downloads", "model.download", "model.cancel_download", "model.delete_file", "model.rename", "model.compare", "model.compared", "model.tests", "model.test", "model.stop_test"], after: ["settings"]),
    CapabilityRow(name: "page_layouts", calls: ["page_layout.wanted", "page_layout.answer"], after: ["artifacts", "watch"]),
    CapabilityRow(name: "pause_work", calls: ["work.pause", "work.resume"], after: ["link"]),
    CapabilityRow(name: "phone", calls: ["phone.get", "phone.pair", "phone.unpair"], after: ["settings", "notices"]),
    CapabilityRow(name: "privacy", calls: ["privacy.left", "privacy.keep_here", "privacy.set_keep_here"], after: ["sessions"]),
    CapabilityRow(name: "protections", calls: ["protection.list", "protection.drill"], after: ["sessions", "operations"]),
    CapabilityRow(name: "run_record", calls: ["run.step", "run.changes", "run.change", "record.blob", "sent.list", "sent.get"], after: ["sessions"]),
    CapabilityRow(name: "undo", calls: ["undo.plan", "undo.apply"], after: ["sessions"]),
    CapabilityRow(name: "settings", calls: ["settings.get", "settings.set"], after: ["sessions"]),
    CapabilityRow(name: "rules", calls: ["rule.list", "permission.set", "rule.remove", "instructions.get", "instructions.save"], after: ["settings"]),
    CapabilityRow(name: "skills", calls: ["skill.list", "skill.get", "skill.save", "skill.go_back", "skill.switch", "skill.let_out", "skill.remove"], after: ["sessions"]),
    CapabilityRow(name: "skill_adding", calls: ["skill.look_link", "skill.look_file", "skill.add"], after: ["skills"]),
    CapabilityRow(name: "usage", calls: ["usage.limits", "usage.view", "usage.set_limits", "usage.chat", "usage.answer"], after: ["settings"]),
]
