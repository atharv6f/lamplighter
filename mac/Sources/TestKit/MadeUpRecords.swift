// Made-up records for tests, each built from a small JSON object through the
// same decoder the link uses, so a record a test makes is one the service
// could send. A test names only the fields it cares about.

import Foundation
import LinkRecords

/// Builders of made-up records.
public enum MadeUp {
    /// A session of the kind given, perhaps with an open question.
    public static func session(_ id: String, kind: String = "chat", question: String? = nil)
        -> Session
    {
        record(
            sessionBase,
            ["id": .string(id), "session_kind": .string(kind), "question": text(question)])
    }

    /// A session with fields set beyond the made-up ones, as the contract
    /// writes them.
    public static func session(_ id: String, with fields: [String: Json]) -> Session {
        record(
            sessionBase,
            fields.merging(["id": .string(id)]) { given, _ in given }
                .merging(["session_kind": .string("chat")]) { given, _ in given })
    }

    /// The answer to `link.hello` of a service of the role given, listing
    /// the capabilities given.
    public static func hello(
        _ capabilities: [String], role: String = "service", proofs: [ProofKind] = []
    )
        -> LinkHelloReturns
    {
        LinkHelloReturns(
            protocol: 1, minor: 0, role: LinkRole(rawValue: role), capabilities: capabilities,
            limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
            owner: OwnerFacts(phonePaired: false), proofs: proofs, codeRevision: "made-up")
    }

    /// A folder of the side menu.
    public static func folder(_ id: String, name: String) -> Folder {
        Folder(id: FolderId(rawValue: id), name: name, sessions: 0)
    }

    /// A question in a session, open unless it has an ending.
    public static func question(_ id: String, session: String, ending: String? = nil) -> Question {
        record(
            questionBase,
            ["id": .string(id), "session": .string(session), "ending": text(ending)])
    }

    /// A question with fields set beyond the made-up ones, as the contract
    /// writes them.
    public static func question(_ id: String, session: String, with fields: [String: Json])
        -> Question
    {
        record(
            questionBase,
            fields.merging(["id": .string(id), "session": .string(session)]) { given, _ in given })
    }

    /// A message that waits in a session.
    public static func waiting(_ message: String, session: Session) -> WaitingMessage {
        let item: MessageItem = record(messageBase, ["id": .string(message)])
        return record("{}", ["message": encoded(item), "session": encoded(session)])
    }

    /// An entry of what needs the owner, of the kind given.
    public static func attention(_ id: String, kind: String = "question") -> AttentionEntry {
        record(attentionBase, ["id": .string(id), "kind": .string(kind)])
    }

    /// An entry with fields set beyond the made-up ones, as the contract
    /// writes them.
    public static func attention(_ id: String, with fields: [String: Json]) -> AttentionEntry {
        record(
            attentionBase,
            ["kind": .string("question")].merging(fields) { $1 }.merging(["id": .string(id)]) {
                $1
            })
    }

    /// A run of a session, in the state given.
    public static func run(_ id: String, session: String, state: String = "running") -> Run {
        record(runBase, ["id": .string(id), "session": .string(session), "state": .string(state)])
    }

    /// A run with fields set beyond the made-up ones, as the contract writes
    /// them.
    public static func run(_ id: String, session: String, with fields: [String: Json]) -> Run {
        record(
            runBase,
            fields.merging(["id": .string(id), "session": .string(session)]) { given, _ in given })
    }

    /// A notice of the kind given.
    public static func notice(_ id: String, kind: String = "safe_mode") -> Notice {
        record(noticeBase, ["id": .string(id), "notice_kind": .string(kind)])
    }

    /// An operation in the state given.
    public static func operation(_ id: String, state: String = "running") -> LinkOperation {
        record(operationBase, ["id": .string(id), "state": .string(state)])
    }

    /// A key the service takes a signature from.
    public static func key(_ id: String) -> SigningKey {
        record(keyBase, ["id": .string(id)])
    }

    /// A message item, saved the seconds given after a made-up start.
    public static func messageItem(_ id: String, second: Int) -> Item {
        record(messageBase, ["id": .string(id), "at": .string(madeUpSecond(second))])
    }

    /// A reply item, perhaps with the `out_id` of its row in the outbox.
    public static func replyItem(_ id: String, second: Int, outId: String? = nil) -> Item {
        record(
            replyBase,
            ["id": .string(id), "at": .string(madeUpSecond(second)), "out_id": text(outId)])
    }

    /// A page of a timeline, oldest first.
    public static func timelinePage(
        _ items: [Item], runs: [Run] = [], earlier: String? = nil, at place: Pos
    ) -> SessionTimelineReturns {
        SessionTimelineReturns(
            items: items, runs: runs, earlier: earlier.map { Cursor(rawValue: $0) }, atPos: place)
    }

    /// The service's status, in the state given.
    public static func status(_ state: String = "running") -> Status {
        record(statusBase, ["state": .string(state)])
    }

    /// The service's status with fields set beyond the made-up ones, as the
    /// contract writes them.
    public static func status(with fields: [String: Json]) -> Status {
        record(statusBase, fields)
    }

    /// A snapshot of a new stream.
    public static func snapshot(
        head: Pos, startOver: Bool = false, status: Status = status(), questions: [Question] = [],
        attention: [AttentionEntry] = [], waiting: [WaitingMessage] = [], revs: [String: Rev] = [:]
    ) -> WatchOpenReturns {
        WatchOpenReturns(
            headPos: head, startOver: startOver, status: status, questions: questions,
            attention: attention, waiting: waiting, revs: revs)
    }
}

private let markedText =
    #"{"source": "harness", "text": "made-up text", "cut": false, "unseen": []}"#

private let sessionBase = #"""
    {"began_on": "mac", "reply_place": "mac", "kept_here": false, "read_outside": false,
     "mode": "auto", "thinking": "normal", "answers": "normal", "started_at": "2026-12-09T22:15:04Z", "last_at": "2026-12-09T22:15:04Z",
     "state": "idle"}
    """#

private let questionBase = """
    {"kind": "question", "run": "made-up-run", "step": "made-up-step",
     "at": "2026-12-09T22:15:04Z", "expires_at": "2026-12-09T22:15:04Z", "level": "press",
     "accepts": ["presence"], "summary": \(markedText), "tool": "made-up tool",
     "label": "used_tool", "action_class": "read", "arguments": [], "can_undo": false,
     "outward": false,
     "rule": "made-up rule", "rule_reason": \(markedText), "shown": "made-up-hash",
     "asked_on": "mac"}
    """

private let messageBase = """
    {"kind": "message", "at": "2026-12-09T22:15:04Z", "text": \(markedText),
     "sent_from": "mac", "kept": false, "taken_back": false}
    """

private let runBase = #"""
    {"trigger": "message", "attempt": 1, "started_at": "2026-12-09T22:15:04Z",
     "differs": false, "kept_here": false, "mode": "auto", "answers": "normal", "config": "made-up-config",
     "code_revision": "made-up-revision", "changes": 0, "can_undo": false, "second_look": [],
     "seen": false}
    """#

private let noticeBase = """
    {"at": "2026-12-09T22:15:04Z", "text": \(markedText), "needs_you": false, "to_phone": false}
    """

private let operationBase = #"""
    {"started_by": "made-up", "started_at": "2026-12-09T22:15:04Z"}
    """#

private let keyBase = #"""
    {"public_key": "bWFkZS11cA==", "algorithm": "p256_sha256", "anchor": "store",
     "enrolled_at": "2026-12-09T22:15:04Z", "uses": 0}
    """#

private let replyBase = """
    {"kind": "reply", "reply_kind": "reply", "text": \(markedText), "held": false,
     "maybe_repeat": false}
    """

/// A time the seconds given after 2026-12-09 22:00:00, the made-up start.
private func madeUpSecond(_ second: Int) -> String {
    let minutes = String(second / 60)
    let seconds = String(second % 60)
    let pad = { (text: String) in text.count == 1 ? "0" + text : text }
    return "2026-12-09T22:\(pad(minutes)):\(pad(seconds))Z"
}

private let attentionBase = """
    {"kind": "question", "since": "2026-12-09T22:15:04Z", "line": \(markedText)}
    """

private let statusBase = #"""
    {"now": "2026-12-09T22:15:04Z", "up_since": "2026-12-09T22:15:04Z", "working": [],
     "asking": [],
     "today": {"day": "2026-12-09", "runs": 0, "spent": 0, "cap": 100, "cap_runs": 10,
               "unpriced_calls": 0, "resets_at": "2026-12-09T22:15:04Z"},
     "phone": {"set_up": false, "from_others": 0}, "heartbeat": {"set_up": false},
     "programs": [], "next_jobs": [], "results_waiting": 0, "keep_here": false}
    """#

private func text(_ value: String?) -> Json {
    value.map(Json.string) ?? .null
}

private func encoded(_ value: some Encodable) -> Json {
    decoded(Json.self, from: encode(value))
}

/// The base object, written as JSON, with the fields given laid over it,
/// decoded as a record.
private func record<Record: Decodable>(_ base: String, _ fields: [String: Json]) -> Record {
    let object = decoded([String: Json].self, from: Data(base.utf8))
    return decoded(Record.self, from: encode(object.merging(fields) { _, given in given }))
}

private func encode(_ value: some Encodable) -> Data {
    do {
        return try JSONEncoder().encode(value)
    } catch {
        preconditionFailure("A made-up record did not encode")
    }
}

private func decoded<Value: Decodable>(_: Value.Type, from data: Data) -> Value {
    do {
        return try JSONDecoder().decode(Value.self, from: data)
    } catch {
        preconditionFailure("A made-up record did not decode")
    }
}
