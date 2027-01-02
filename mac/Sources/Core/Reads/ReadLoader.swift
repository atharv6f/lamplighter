// The reads a screen names: sending them when it opens, their four states,
// where each answer lives, and the three cases a read is sent again by
// itself.

import Foundation
import LinkRecords
import Observation
import Ports

/// What a screen has of one read it named.
public enum ReadState<Answer: Sendable>: Sendable {
    /// No open screen has named the read.
    case notAsked
    /// The read was sent and nothing has come back yet.
    case loading
    /// The answer came.
    case loaded(Answer)
    /// The read failed, and the screen says why.
    case failed(ReadFailure)
}

extension ReadState: Equatable where Answer: Equatable {}

/// Why a read failed.
public enum ReadFailure: Sendable, Equatable {
    /// The service refused it.
    case refused(ErrorData)
    /// No answer came in time, or the connection ended first.
    case noAnswer
    /// The answer came and did not read: "This could not be read".
    case notReadable
    /// No connection was open.
    case notLinked
}

/// The answer of a read that fills a table of the store. The screen's builder
/// reads the store, never an answer kept aside, so it cannot draw an older
/// record than the stream has brought since.
public struct InTheStore: Sendable, Equatable {
    /// Makes the value.
    public init() {}
}

/// The reads of one source.
///
/// A read is sent when a screen that names it opens, never before, and is held
/// while any screen that named it is open. It is sent again by itself in three
/// cases only: after `not_ready`, once the status is `serving`; once after a
/// refusal of kind `transient`, `throttled` or `timeout`, when its wait is
/// over; and after a reconnect. Any other failure is shown, and the owner's
/// "Try again" sends it.
@MainActor @Observable public final class ReadLoader {
    let client: LinkClient
    let store: Store
    let clock: any Clock
    var entries: [ReadKey: ReadEntry] = [:]
    /// The told marks as the last arrival left them, to see which moved.
    private var marksSeen: [String: Rev] = [:]
    /// The programs beside the service as the last look found them.
    private var programsSeen: [Program]?
    /// Answers that stand for reads, in a picture. None in the apps.
    var heldAnswers: [HeldAnswer] = []

    /// Makes the loader of one source, with that source's client and store.
    public init(client: LinkClient, store: Store, clock: any Clock) {
        self.client = client
        self.store = store
        self.clock = clock
    }

    /// A screen that names the read has opened. The read is sent, unless a
    /// send of it is on its way already, and this returns once it settled.
    public func open<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) async {
        guard heldAnswer(call, params) == nil else { return }
        await hold(ReadKey(call.row.name, params)) { [weak self] entry in
            await self?.send(call, params, entry)
        }
    }

    /// Holds a read for one more open screen, and sends it unless a send of
    /// it is on its way already.
    func hold(_ key: ReadKey, send: @escaping @MainActor (ReadEntry) async -> Void) async {
        let entry = entries[key] ?? ReadEntry(key, send: send)
        entries[key] = entry
        entry.screens += 1
        if case .loading = entry.state { return }
        if entry.holdsToldMark(of: store) { return }
        await entry.send(entry)
    }

    /// A screen that named the read has closed. Once no open screen names it,
    /// it is forgotten, but for a collection's read: its rows and their mark
    /// are kept, so opening it again reads only when the collection moved.
    public func close<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) {
        let key = ReadKey(call.row.name, params)
        guard let entry = entries[key] else { return }
        entry.screens -= 1
        if entry.screens <= 0, entry.collection == nil {
            entries[key] = nil
        }
    }

    /// What the screens have of a read whose answer the loader keeps.
    public func state<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params)
        -> ReadState<Returns>
    {
        if let held = heldAnswer(call, params) {
            return held.state(as: Returns.self)
        }
        return switch entries[ReadKey(call.row.name, params)]?.state {
        case nil, .notAsked: .notAsked
        case .loading: .loading
        case .failed(let failure): .failed(failure)
        case .loaded(let answer): (answer as? Returns).map { .loaded($0) } ?? .notAsked
        }
    }

    /// The newest answer of a read an open screen holds, also when a later
    /// send of it failed: what a screen drew stays over a short break in the
    /// connection.
    func newestAnswer<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) -> Returns?
    {
        if case .loaded(let answer) = state(call, params) { return answer }
        return entries[ReadKey(call.row.name, params)]?.newest as? Returns
    }

    /// How many times a read an open screen holds was sent when its newest
    /// answer was. It moves with each answer, also when the answer is the
    /// same as the one before.
    func answerNumber<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) -> Int {
        entries[ReadKey(call.row.name, params)]?.applied ?? 0
    }

    /// How many times a read an open screen holds was sent.
    func sendNumber<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) -> Int {
        entries[ReadKey(call.row.name, params)]?.sent ?? 0
    }

    /// What the screens have of a read that fills the store. Its answer is
    /// in the store.
    public func state<Params, Returns: StoreFilling>(
        _ call: Call<Params, Returns>, _ params: Params
    ) -> ReadState<InTheStore> {
        switch entries[ReadKey(call.row.name, params)]?.state {
        case nil, .notAsked: .notAsked
        case .loading: .loading
        case .failed(let failure): .failed(failure)
        case .loaded: .loaded(InTheStore())
        }
    }

    /// The owner pressed "Try again" on a read an open screen holds. A list
    /// is read again from its first page.
    public func tryAgain<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) async {
        guard let entry = entries[ReadKey(call.row.name, params)] else { return }
        entry.triedAgainBySelf = false
        await entry.send(entry)
    }

    /// The connection came back. Every read an open screen holds is sent
    /// again, since changes may have been missed while it was down.
    public func reconnected() async {
        await sendAgain(entries.values.filter { $0.screens > 0 })
    }

    /// Sends every read again that an open screen holds and that failed.
    func sendTheFailed() async {
        await sendAgain(
            entries.values.filter { entry in
                if case .failed = entry.state { entry.screens > 0 } else { false }
            })
    }

    /// The status changed. Once it is `serving`, every read refused with
    /// `not_ready` is sent again.
    public func statusChanged() async {
        guard store.status?.state == .serving else { return }
        await sendAgain(entries.values.filter { $0.screens > 0 && $0.waitsForServing })
    }

    /// Lines from the service were applied. Every open screen's read that
    /// one of them feeds goes again, and so does every collection's read
    /// whose rows are behind the mark told.
    public func arrived(_ arrivals: [ReadArrival]) async {
        let moved = movedMarks()
        var all = moved.isEmpty ? arrivals : arrivals + [.marksMoved(moved)]
        if programsChanged() {
            all.append(.programsChanged)
        }
        let open = entries.values.filter { $0.screens > 0 }
        let behind = open.filter { $0.markIsBehind(in: store) }
        let fed = open.filter { entry in
            guard let row = entry.feeds else { return false }
            return all.contains { row.feeds($0, entry.params, store) }
        }
        await withTaskGroup(of: Void.self) { group in
            for entry in behind {
                group.addTask { await self.sendSoon(entry) { $0.markIsBehind(in: self.store) } }
            }
            for entry in fed {
                group.addTask { await self.sendSoon(entry) { _ in true } }
            }
        }
    }

    /// The collections whose told mark moved since the last look.
    private func movedMarks() -> Set<String> {
        let told = store.toldMarks
        let before = marksSeen
        marksSeen = told
        return Set(told.keys).union(before.keys).filter { told[$0] != before[$0] }
    }

    /// Whether a program beside the service went away or came back since the
    /// last look. The first look has nothing to compare with.
    private func programsChanged() -> Bool {
        guard let told = store.status?.programs else { return false }
        defer { programsSeen = told }
        return programsSeen.map { $0 != told } ?? false
    }

    private func sendAgain(_ chosen: [ReadEntry]) async {
        await withTaskGroup(of: Void.self) { group in
            for entry in chosen {
                group.addTask { await entry.send(entry) }
            }
        }
    }

    /// Sends a read again while it is still needed, but no sooner than a
    /// second after its last send: a read fed by a collection that moves on
    /// every change would otherwise be sent on every change.
    func sendSoon(_ entry: ReadEntry, while needed: @MainActor (ReadEntry) -> Bool) async {
        guard !entry.waitsToSendAgain else { return }
        let wait = (entry.lastSent ?? -1) + 1 - clock.elapsed()
        if wait > 0 {
            entry.waitsToSendAgain = true
            let waited = await clock.wait(seconds: wait)
            entry.waitsToSendAgain = false
            guard waited else { return }
        }
        guard entry.screens > 0, needed(entry) else { return }
        await entry.send(entry)
    }

    /// After an answer is applied: if the collection moved meanwhile, the
    /// read goes again.
    func followMark(of entry: ReadEntry) {
        guard entry.screens > 0, entry.markIsBehind(in: store) else { return }
        Task { await sendSoon(entry) { $0.markIsBehind(in: self.store) } }
    }

    private func send<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, _ entry: ReadEntry
    ) async {
        let number = entry.begin(at: clock.elapsed(), told: entry.toldMark(in: store))
        let answer = await client.read(call, params) { [weak self, weak entry] answer in
            self?.take(answer, number, entry)
        }
        await settle(answer, number, entry)
    }

    /// Runs when the answer arrives, before the next line is taken, even when
    /// it comes after the call's time ran out. An answer older than the
    /// newest applied is dropped: reads may be answered in any order.
    private func take<Returns: Sendable>(_ answer: Returns, _ number: Int, _ entry: ReadEntry?) {
        let filling = answer as? any StoreFilling
        filling?.fill(store)
        guard let entry, number > entry.applied else { return }
        entry.applied = number
        entry.triedAgainBySelf = false
        // Every collection's read that is not a list gives its mark.
        entry.heldMark = (answer as? any MarkedAnswer)?.rev
        entry.state = .loaded(filling == nil ? answer : InTheStore())
        followMark(of: entry)
    }

    /// Puts a send's failure into the state, or sends again where a rule says
    /// so. A send made after this one owns the state instead.
    func settle<Returns>(_ answer: CallAnswer<Returns>, _ number: Int, _ entry: ReadEntry) async {
        guard entry.sent == number, let failure = ReadFailure(answer) else { return }
        if case .refused(let error) = failure {
            await refused(error, number, entry)
        } else {
            entry.state = .failed(failure)
        }
    }

    private func refused(_ error: ErrorData, _ number: Int, _ entry: ReadEntry) async {
        if error.reason == "not_ready" {
            entry.waitsForServing = true
        } else if error.kind == .tooLarge, entry.halve() {
            await entry.send(entry)
            return
        } else if Self.passing.contains(error.kind), !entry.triedAgainBySelf {
            entry.triedAgainBySelf = true
            let seconds = Double(error.retryAfterMs ?? 1000) / 1000
            guard await clock.wait(seconds: seconds), entry.screens > 0, entry.sent == number
            else { return }
            await entry.send(entry)
            return
        }
        entry.state = .failed(.refused(error))
        guard error.reason == "no_such" else { return }
        // It says what is so at that mark, as an answer does. Were the mark of
        // the last answer kept, a thing brought back could not be told from
        // one that never went: the mark may then be what it was before.
        entry.heldMark = entry.markWhenSent
        followMark(of: entry)
    }

    /// The kinds of refusal that may pass by themselves.
    private static let passing: Set<FailureKind> = [.transient, .throttled, .timeout]
}

extension ReadFailure {
    /// The failure a call's answer is, or nil for an answer.
    init?<Returns>(_ answer: CallAnswer<Returns>) {
        switch answer {
        case .answered: return nil
        case .refused(let error): self = .refused(error)
        case .noAnswer: self = .noAnswer
        case .notDecoded: self = .notReadable
        case .notLinked: self = .notLinked
        }
    }
}

/// One read: its call's name and the params a screen named it with. Every
/// page of a list is held under it: a page asks with its own cursor and
/// limit.
struct ReadKey: Hashable {
    let call: String
    let params: String

    init(_ call: String, _ params: some Encodable) {
        self.call = call
        // Sorted, so the same params always give the same text.
        let encoder = JSONEncoder()
        encoder.outputFormatting = .sortedKeys
        self.params = String(decoding: (try? encoder.encode(params)) ?? Data(), as: UTF8.self)
    }
}

/// What the loader holds of one read. It is observed itself: a screen that
/// reads a state is told when that entry changes, not only when a read is
/// added or forgotten.
@MainActor @Observable final class ReadEntry {
    /// How many open screens name the read.
    var screens = 0
    var state = HeldState.notAsked {
        didSet { if case .loaded(let answer) = state { newest = answer } }
    }
    /// The newest answer, which stays when a later read fails.
    private(set) var newest: (any Sendable)?
    /// The number of the newest send.
    var sent = 0
    /// The number of the send whose answer was applied last.
    var applied = 0
    /// Whether the one send after a passing refusal was made.
    var triedAgainBySelf = false
    /// For a collection's read: the collection's name, the mark of the rows
    /// held, when it was last sent, and whether a send waits for its second
    /// to pass.
    let collection: String?
    var heldMark: Rev?
    /// The mark told when the read was last sent.
    var markWhenSent: Rev?
    /// What feeds the read, when it is not a collection's own, and the
    /// params it was named with, which a row may look at.
    let feeds: ReadFeedRow?
    let params: Json
    var lastSent: Double?
    var waitsToSendAgain = false
    var waitsForServing = false
    /// For a list: how many records a page asks for, whether that was halved
    /// after `too_large`, the pages held, where the next one starts, and
    /// whether more can be read.
    var limit: Int?
    var halved = false
    var pages: [any Sendable] = []
    var next: Cursor?
    var more = MorePages.end
    /// Sends the read again, with the call and params it was named with.
    let send: @MainActor (ReadEntry) async -> Void

    init(_ key: ReadKey, send: @escaping @MainActor (ReadEntry) async -> Void) {
        collection = collectionRows.first { $0.read == key.call }?.name
        feeds = readFeedRows.first { $0.read == key.call }
        params = (try? JSONDecoder().decode(Json.self, from: Data(key.params.utf8))) ?? .null
        self.send = send
    }

    /// Numbers a new send, made at the mark told, and shows it as loading,
    /// unless an answer is on screen: the old answer stays until the new one
    /// comes.
    func begin(at moment: Double, told: Rev?) -> Int {
        lastSent = moment
        markWhenSent = told
        sent += 1
        waitsForServing = false
        if case .loaded = state {
            return sent
        }
        state = .loading
        return sent
    }

    /// Halves a list's page once, and says whether it did.
    func halve() -> Bool {
        guard let limit, !halved else { return false }
        halved = true
        self.limit = max(1, limit / 2)
        return true
    }
}

/// A read's state with its answer of any type.
enum HeldState {
    case notAsked
    case loading
    case loaded(any Sendable)
    case failed(ReadFailure)
}
