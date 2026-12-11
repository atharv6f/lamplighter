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
    private let client: LinkClient
    private let store: Store
    private let clock: any Clock
    private var entries: [ReadKey: ReadEntry] = [:]

    /// Makes the loader of one source, with that source's client and store.
    public init(client: LinkClient, store: Store, clock: any Clock) {
        self.client = client
        self.store = store
        self.clock = clock
    }

    /// A screen that names the read has opened. The read is sent, unless a
    /// send of it is on its way already, and this returns once it settled.
    public func open<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) async {
        let key = ReadKey(call.row.name, params)
        let entry =
            entries[key]
            ?? ReadEntry { [weak self] entry in
                await self?.send(call, params, entry)
            }
        entries[key] = entry
        entry.screens += 1
        if case .loading = entry.state { return }
        await send(call, params, entry)
    }

    /// A screen that named the read has closed. Once no open screen names it,
    /// it is forgotten.
    public func close<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) {
        let key = ReadKey(call.row.name, params)
        guard let entry = entries[key] else { return }
        entry.screens -= 1
        if entry.screens <= 0 {
            entries[key] = nil
        }
    }

    /// What the screens have of a read whose answer the loader keeps.
    public func state<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params)
        -> ReadState<Returns>
    {
        switch entries[ReadKey(call.row.name, params)]?.state {
        case nil, .notAsked: .notAsked
        case .loading: .loading
        case .failed(let failure): .failed(failure)
        case .loaded(let answer): (answer as? Returns).map { .loaded($0) } ?? .notAsked
        }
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

    /// The owner pressed "Try again" on a read an open screen holds.
    public func tryAgain<Params, Returns>(_ call: Call<Params, Returns>, _ params: Params) async {
        guard let entry = entries[ReadKey(call.row.name, params)] else { return }
        entry.triedAgainBySelf = false
        await send(call, params, entry)
    }

    /// The connection came back. Every read an open screen holds is sent
    /// again, since changes may have been missed while it was down.
    public func reconnected() async {
        await sendAgain(Array(entries.values))
    }

    /// The status changed. Once it is `serving`, every read refused with
    /// `not_ready` is sent again.
    public func statusChanged() async {
        guard store.status?.state == .serving else { return }
        await sendAgain(entries.values.filter(\.waitsForServing))
    }

    private func sendAgain(_ chosen: [ReadEntry]) async {
        await withTaskGroup(of: Void.self) { group in
            for entry in chosen {
                group.addTask { await entry.send(entry) }
            }
        }
    }

    private func send<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, _ entry: ReadEntry
    ) async {
        entry.sent += 1
        let number = entry.sent
        entry.waitsForServing = false
        if case .loaded = entry.state {
            // The old answer stays on screen until the new one comes.
        } else {
            entry.state = .loading
        }
        let answer = await client.read(call, params) { [weak self, weak entry] answer in
            self?.take(answer, number, entry)
        }
        // A send made after this one owns the state now.
        guard entry.sent == number else { return }
        switch answer {
        case .answered:
            break
        case .refused(let error):
            await refused(error, number, entry)
        case .noAnswer:
            entry.state = .failed(.noAnswer)
        case .notDecoded:
            entry.state = .failed(.notReadable)
        case .notLinked:
            entry.state = .failed(.notLinked)
        }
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
        entry.state = .loaded(filling == nil ? answer : InTheStore())
    }

    private func refused(_ error: ErrorData, _ number: Int, _ entry: ReadEntry) async {
        if error.reason == "not_ready" {
            entry.waitsForServing = true
        } else if Self.passing.contains(error.kind), !entry.triedAgainBySelf {
            entry.triedAgainBySelf = true
            let seconds = Double(error.retryAfterMs ?? 1000) / 1000
            guard await clock.wait(seconds: seconds), entry.screens > 0, entry.sent == number
            else { return }
            await entry.send(entry)
            return
        }
        entry.state = .failed(.refused(error))
    }

    /// The kinds of refusal that may pass by themselves.
    private static let passing: Set<FailureKind> = [.transient, .throttled, .timeout]
}

/// One read: its call's name and the params a screen named it with.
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
@MainActor @Observable private final class ReadEntry {
    /// How many open screens name the read.
    var screens = 0
    var state = HeldState.notAsked
    /// The number of the newest send.
    var sent = 0
    /// The number of the send whose answer was applied last.
    var applied = 0
    /// Whether the one send after a passing refusal was made.
    var triedAgainBySelf = false
    var waitsForServing = false
    /// Sends the read again, with the call and params it was named with.
    let send: @MainActor (ReadEntry) async -> Void

    init(send: @escaping @MainActor (ReadEntry) async -> Void) {
        self.send = send
    }
}

/// A read's state with its answer of any type.
private enum HeldState {
    case notAsked
    case loading
    case loaded(any Sendable)
    case failed(ReadFailure)
}
