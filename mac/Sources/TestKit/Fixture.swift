// A fixture: one JSON file that puts one screen into one state. Its records
// are the contract's own records, so a fixture cannot hold what the service
// would never send. The words in it are made up.

import Core
import Foundation
import LinkRecords

/// One screen in one state.
public struct Fixture: Decodable, Sendable {
    /// The screen's name, as the table of screens writes it, or the name of
    /// a state no screen of the canvas draws.
    public let screen: String
    /// Where the window is.
    public let route: FixtureRoute
    /// The moment the picture is taken.
    public let now: Time
    /// The source the screen draws.
    public let source: FixtureSource
    /// The main source's state.
    public let watcher: FixtureWatcher
    /// What the source's `link.hello` answered.
    public let hello: LinkHelloReturns
    /// What the store holds.
    public let records: FixtureRecords
    /// The answers to reads that fill no table of the store.
    public let reads: [FixtureRead]
    /// The answers to acts, in order, for the scripted link.
    public let acts: [FixtureAct]
    /// The results of Mac steps, for the scripted link.
    public let steps: [FixtureStep]
    /// What only the view holds, such as typed text or an open menu. Each
    /// screen's view reads its own fields.
    public let local: [String: Json]
    /// A second source's hello and records: the reader's or the trial copy's.
    public let secondSource: FixtureSecondSource?
    /// The window's size, the size of the screen's picture.
    public let app: FixtureSize

    private enum CodingKeys: String, CodingKey {
        case screen, route, now, source, watcher, hello, records, reads, acts, steps, local, app
        case secondSource = "second_source"
    }

    /// Reads a fixture. The lists and `local` may be left out when empty.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        screen = try fields.decode(String.self, forKey: .screen)
        route = try fields.decode(FixtureRoute.self, forKey: .route)
        now = try fields.decode(Time.self, forKey: .now)
        source = try fields.decode(FixtureSource.self, forKey: .source)
        watcher = try fields.decode(FixtureWatcher.self, forKey: .watcher)
        hello = try fields.decode(LinkHelloReturns.self, forKey: .hello)
        records = try fields.decode(FixtureRecords.self, forKey: .records)
        reads = try fields.decodeIfPresent([FixtureRead].self, forKey: .reads) ?? []
        acts = try fields.decodeIfPresent([FixtureAct].self, forKey: .acts) ?? []
        steps = try fields.decodeIfPresent([FixtureStep].self, forKey: .steps) ?? []
        local = try fields.decodeIfPresent([String: Json].self, forKey: .local) ?? [:]
        secondSource = try fields.decodeIfPresent(FixtureSecondSource.self, forKey: .secondSource)
        app = try fields.decode(FixtureSize.self, forKey: .app)
    }

    /// Reads the fixture in a file.
    public init(contentsOf file: URL) throws {
        // Read by its path: Data's own loader would also fetch an address.
        guard let data = FileManager.default.contents(atPath: file.path) else {
            throw CocoaError(.fileReadNoSuchFile)
        }
        self = try JSONDecoder().decode(Fixture.self, from: data)
    }
}

/// Which source a screen draws.
public enum FixtureSource: String, Decodable, Sendable {
    /// The owner's own service.
    case main
    /// The reader of a service that is not running.
    case reader
    /// The trial copy.
    case trial
}

/// What a store holds, table by table. A table left out is empty.
public struct FixtureRecords: Decodable, Sendable {
    /// The service's status. With none, the store holds no snapshot, so no
    /// question, entry of what needs the owner or waiting message either.
    public let status: Status?
    /// The sessions.
    public let sessions: [Session]
    /// The side menu's folders.
    public let folders: [Folder]
    /// The runs.
    public let runs: [Run]
    /// The open questions.
    public let questions: [Question]
    /// What needs the owner.
    public let attention: [AttentionEntry]
    /// The messages that wait.
    public let waiting: [WaitingMessage]
    /// Each held timeline's items, oldest first, by its session's id.
    public let timelines: [String: [Item]]
    /// The notices.
    public let notices: [Notice]
    /// The operations.
    public let operations: [LinkOperation]
    /// The keys the service takes a signature from, when they were read.
    public let keys: [SigningKey]?
    /// What the service told last that is nowhere saved, in order, such as
    /// what a model thinks now.
    public let signals: [Signal]

    private enum CodingKeys: String, CodingKey {
        case status, sessions, folders, runs, questions, attention, waiting, timelines, notices
        case operations, keys, signals
    }

    /// Reads the tables, each left out when empty.
    public init(from decoder: any Decoder) throws {
        let tables = try decoder.container(keyedBy: CodingKeys.self)
        status = try tables.decodeIfPresent(Status.self, forKey: .status)
        sessions = try tables.decodeIfPresent([Session].self, forKey: .sessions) ?? []
        folders = try tables.decodeIfPresent([Folder].self, forKey: .folders) ?? []
        runs = try tables.decodeIfPresent([Run].self, forKey: .runs) ?? []
        questions = try tables.decodeIfPresent([Question].self, forKey: .questions) ?? []
        attention = try tables.decodeIfPresent([AttentionEntry].self, forKey: .attention) ?? []
        waiting = try tables.decodeIfPresent([WaitingMessage].self, forKey: .waiting) ?? []
        timelines = try tables.decodeIfPresent([String: [Item]].self, forKey: .timelines) ?? [:]
        notices = try tables.decodeIfPresent([Notice].self, forKey: .notices) ?? []
        operations = try tables.decodeIfPresent([LinkOperation].self, forKey: .operations) ?? []
        keys = try tables.decodeIfPresent([SigningKey].self, forKey: .keys)
        signals = try tables.decodeIfPresent([Signal].self, forKey: .signals) ?? []
    }
}

/// A read's call and params, and how the service answers it.
public struct FixtureRead: Decodable, Sendable {
    /// The call's name.
    public let method: String
    /// The params, as the client sends them. Left out, any params.
    public let params: [String: Json]?
    /// The answer.
    public let answer: FixtureAnswer
}

/// How the service answers a call in a fixture.
public enum FixtureAnswer: Decodable, Sendable {
    /// With this result.
    case result(Json)
    /// With this refusal.
    case refused(ErrorData)
    /// Never, so the screen stays loading.
    case never

    private enum CodingKeys: String, CodingKey {
        case result, error
    }

    /// Reads `{"result": ...}`, `{"error": ...}` or `"never"`.
    public init(from decoder: any Decoder) throws {
        if let word = try? decoder.singleValueContainer().decode(String.self), word == "never" {
            self = .never
            return
        }
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        if let refusal = try fields.decodeIfPresent(ErrorData.self, forKey: .error) {
            self = .refused(refusal)
        } else {
            self = .result(try fields.decode(Json.self, forKey: .result))
        }
    }
}

/// An act's answer, and the stream's lines after it.
public struct FixtureAct: Decodable, Sendable {
    /// The act's name.
    public let method: String
    /// The answer.
    public let answer: FixtureAnswer
    /// The stream's messages the service sends after the answer, in order.
    public let then: [FixtureStreamMessage]

    private enum CodingKeys: String, CodingKey {
        case method, answer, then
    }

    /// Reads an act; `then` may be left out when nothing follows.
    public init(from decoder: any Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        method = try fields.decode(String.self, forKey: .method)
        answer = try fields.decode(FixtureAnswer.self, forKey: .answer)
        then = try fields.decodeIfPresent([FixtureStreamMessage].self, forKey: .then) ?? []
    }
}

/// One message of the stream, as the service sends it.
public struct FixtureStreamMessage: Decodable, Sendable {
    /// `watch.changes`, `watch.signal` or `watch.caught_up`.
    public let method: String
    /// Its params.
    public let params: Json
}

/// A Mac step's scripted result.
public struct FixtureStep: Decodable, Sendable {
    /// The step's name, as the table of steps writes it.
    public let step: String
    /// What the step gives.
    public let result: Json
}

/// The reader's or the trial copy's hello and records, beside the main
/// source's.
public struct FixtureSecondSource: Decodable, Sendable {
    /// Which source it is.
    public let source: FixtureSource
    /// What its `link.hello` answered.
    public let hello: LinkHelloReturns
    /// What its store holds.
    public let records: FixtureRecords
}

/// The window's size, in points.
public struct FixtureSize: Decodable, Sendable, Equatable {
    /// The width.
    public let width: Int
    /// The height.
    public let height: Int
}
