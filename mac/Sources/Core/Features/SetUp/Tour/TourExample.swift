// The made-up app the tour walks through: a few chats, jobs, facts and skills
// of nobody's, read from a file the app carries. They are drawn by the app's
// own pages, so the tour always looks like the app, and are never saved.

import Foundation
import LinkRecords
import Ports

/// The example's records, as the service would send them.
public struct TourExample: Decodable, Sendable {
    let now: Time
    let hello: LinkHelloReturns
    let status: Status
    let sessions: [Session]
    let folders: [Folder]
    let reads: [Read]

    /// A read's call, its params, and its answer.
    struct Read: Decodable, Sendable {
        let method: String
        let params: [String: Json]?
        let result: Json
    }

    /// The job whose row the tour lights.
    public static let job = JobId(rawValue: "flights-to-lisbon")

    /// Reads the example from its file's bytes.
    public init(_ file: Data) throws {
        self = try JSONDecoder().decode(Self.self, from: file)
    }
}

/// The made-up app, open at a stop of the tour.
@MainActor public struct TourApp {
    /// The source its pages are drawn from.
    let source: Source
    private let clock: StandingClock
    private let acts: ActRunner

    /// Puts the example into a source of its own.
    public init(_ example: TourExample) {
        clock = StandingClock(time: example.now.date)
        let source = Source(
            role: .service, transport: NoLink(), clock: self.clock, log: NoLog(),
            appVersion: "example")
        self.source = source
        source.store.applyHello(example.hello)
        source.store.applySnapshot(
            WatchOpenReturns(
                headPos: 1, startOver: false, status: example.status, questions: [],
                attention: [], waiting: [], revs: [:]))
        source.store.applyChanges(
            WatchChangesParams(
                pos: 1, at: example.now,
                changes: example.sessions.map { .session(SessionChange(session: $0)) }))
        source.store.applyRead(
            FolderListReturns(folders: example.folders, rev: Rev(rawValue: "example"), atPos: 1))
        source.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
        source.loader.holdAnswers(
            example.reads.map {
                HeldAnswer(method: $0.method, params: $0.params ?? [:], answer: .result($0.result))
            })
        // The controls draw as in the app only with something to press them
        // through. It sends nothing: the link never opens.
        acts = ActRunner(
            client: source.client, ids: NoIds(), clock: self.clock, log: NoLog(),
            presence: NoProofs(), signer: NoProofs(),
            maySend: { act in
                WatcherState.serving.maySend(act, offered: source.store.facts).sends
            })
    }

    /// What the window draws at a stop.
    public func frame(at stop: TourStop) -> ShellFrame {
        ShellFrame(
            source: source, shell: .main, state: .serving, main: source, acts: acts,
            navigation: Navigation(top: stop.shows), clock: clock,
            services: ShellServices(
                steps: nil, stepSource: .main, setUpDone: {}, setUp: nil, keepHere: nil,
                keySetUp: nil, update: nil, seen: nil, trial: nil,
                switches: AppSwitches(settings: UnsetSwitches()), alerting: nil, opener: nil,
                icons: nil, copies: nil, documents: nil, loginItem: nil, installed: nil,
                uninstalling: nil,
                updates: nil,
                appVersion: "example", ids: NoIds(), homeFolder: nil))
    }
}
