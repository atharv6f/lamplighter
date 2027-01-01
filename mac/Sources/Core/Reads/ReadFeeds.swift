// What feeds a read beside its collection's mark: nothing else tells the app
// that such an answer changed, so each names the arrivals after which an
// open screen's read goes again.

import Foundation
import LinkRecords

/// Something that arrived from the service and may change a read's answer.
public enum ReadArrival: Sendable {
    /// The told marks of these collections moved.
    case marksMoved(Set<String>)
    /// A `status` signal.
    case statusSignal
    /// A program beside the service, such as a model's server, went away or
    /// came back.
    case programsChanged
    /// A `run` change.
    case run(Run)
    /// An `item` change, in its session.
    case item(Item, in: SessionId)
    /// A notice.
    case notice(Notice)
}

/// One read, and whether an arrival feeds it, given the params a screen
/// named the read with and the store.
public struct ReadFeedRow: Sendable {
    /// The read's name.
    public let read: String
    let feeds: @MainActor @Sendable (ReadArrival, Json, Store) -> Bool

    /// A row that decides from the arrival, the read's params and the store.
    public init(
        read: String, feeds: @escaping @MainActor @Sendable (ReadArrival, Json, Store) -> Bool
    ) {
        self.read = read
        self.feeds = feeds
    }

    /// A row fed by the told marks of these collections, and, when asked, by
    /// every `status` signal and every `run` change.
    public static func marks(
        _ read: String, _ collections: Set<String>, statusSignal: Bool = false,
        anyRun: Bool = false
    ) -> ReadFeedRow {
        ReadFeedRow(read: read) { arrival, _, _ in
            switch arrival {
            case .marksMoved(let moved): !moved.isDisjoint(with: collections)
            case .statusSignal: statusSignal
            case .run: anyRun
            case .item, .notice, .programsChanged: false
            }
        }
    }
}

/// Every read that something feeds beside its own collection's mark. A read
/// that has neither goes again only when its screen opens, after a
/// reconnect, and after an act of its screen ends.
///
/// `session.get`, `session.timeline`, `run.get`, `notice.list` and
/// `session.waiting` have no row: the stream's changes and signals keep the
/// store's rows current. `key.list` has none either: the stream reads it
/// again itself on every notice that a key was added or removed.
public let readFeedRows: [ReadFeedRow] = [
    // A chat filed elsewhere or deleted, and a run that may have made one.
    .marks("artifact.list", ["sessions", "folders"], anyRun: true),
    .marks("artifact.of_chat", ["artifacts", "sessions"], anyRun: true),
    .marks("activity.board", ["attention", "jobs", "job_runs"], statusSignal: true, anyRun: true),
    // It names what it keeps up to date, which can be deleted or renamed.
    .marks("job.get", ["jobs", "job_runs", "artifacts"]),
    ReadFeedRow(read: "job.newest") { arrival, _, _ in
        // Besides the jobs and their times, whether the owner has seen a job's
        // run, which is a change of the run.
        switch arrival {
        case .marksMoved(let moved): return !moved.isDisjoint(with: ["jobs", "job_runs"])
        case .run(let run): return run.job != nil
        case .statusSignal, .item, .notice, .programsChanged: return false
        }
    },
    .marks("job.day", ["jobs", "job_runs"]),
    .marks("job.use", ["jobs", "job_runs"]),
    .marks("check.get", ["job_runs"]),
    .marks("audit.sample", ["job_runs"]),
    .marks("candidate.get", ["improvement"]),
    .marks("candidate.list", ["improvement"]),
    .marks("config.list", ["improvement"]),
    .marks("experiment.get", ["experiments"]),
    .marks("connector.get", ["connectors"]),
    .marks("skill.get", ["skills"]),
    .marks("memory.get", ["memory"]),
    .marks("copy.changes", ["copies"]),
    // Which models answer is no part of the collection's mark: a page's act
    // is not refused because a model went away meanwhile.
    ReadFeedRow(read: "model.list") { arrival, _, _ in
        guard case .programsChanged = arrival else { return false }
        return true
    },
    .marks("model.providers", ["models", "secrets"]),
    .marks("model.on_apps", ["models", "downloads"]),
    .marks("session.comments", ["comments"]),
    .marks("artifact.versions", ["artifacts"]),
    // A run can find the rows that were there, which is no new version.
    .marks("artifact.look_up", ["artifacts"], anyRun: true),
    // A chat it was made in can be deleted, and a job can keep another one.
    .marks("artifact.all", ["artifacts", "sessions", "jobs"]),
    // How far a copy is, is where its session's run is.
    .marks("artifact.sends", [], anyRun: true),
    .marks("rule.list", ["settings"]),
    .marks("instructions.get", ["settings"]),
    .marks("usage.limits", ["settings"]),
    // What was used grows as runs work, and its rows go by the names jobs and
    // folders have now and by what is deleted.
    .marks("usage.view", ["folders", "jobs", "job_runs", "deleted"], anyRun: true),
    ReadFeedRow(read: "usage.chat") { arrival, params, _ in
        // A run's changes come as it works, so its use is counted again then.
        guard case .run(let run) = arrival else { return false }
        return params["session"] == .string(run.session.rawValue)
    },
    ReadFeedRow(read: "usage.answer") { arrival, params, _ in
        guard case .run(let run) = arrival else { return false }
        return params["run"] == .string(run.id.rawValue)
    },
    .marks("privacy.keep_here", [], statusSignal: true),
    .marks("privacy.left", [], statusSignal: true),
    ReadFeedRow(read: "run.step") { arrival, params, _ in
        // An item change with that step's id.
        guard case .item(let item, let session) = arrival else { return false }
        return params["step"] == .string(item.idText ?? "")
            && params["session"] == .string(session.rawValue)
    },
    ReadFeedRow(read: "run.changes") { arrival, params, store in
        // A change of that run, or an item change in its session.
        guard case .string(let id) = params["run"] else { return false }
        switch arrival {
        case .run(let run): return run.id.rawValue == id
        case .item(_, let session): return store.runs[RunId(rawValue: id)]?.session == session
        case .marksMoved, .statusSignal, .programsChanged, .notice: return false
        }
    },
    ReadFeedRow(read: "link.list") { arrival, params, _ in
        // A message with a link is an item of the chat it was sent in. What
        // is linked can be named anew or go, which its own list
        // tells, and a chat gains turns.
        switch arrival {
        case .marksMoved(let moved): return !moved.isDisjoint(with: ["sessions", "memory"])
        case .item(_, let session): return params["session"] == .string(session.rawValue)
        case .run, .statusSignal, .programsChanged, .notice: return false
        }
    },
    // Any chat can link it in a message, or let go of it.
    .marks("artifact.links", ["sessions", "artifacts"]),
    .marks("record.day", [], anyRun: true),
    .marks("machinery.get", [], anyRun: true),
    ReadFeedRow(read: "record.decisions") { arrival, _, _ in
        // A tool call's decision and a mode change are each saved as an
        // event that gives an item change.
        guard case .item = arrival else { return false }
        return true
    },
    ReadFeedRow(read: "protection.list") { arrival, _, _ in
        guard case .notice(let notice) = arrival else { return false }
        return notice.noticeKind == .keyEnrolled || notice.noticeKind == .keyRemoved
    },
]

extension Json {
    /// A field of an object, or nil.
    subscript(field: String) -> Json? {
        guard case .object(let fields) = self else { return nil }
        return fields[field]
    }
}
