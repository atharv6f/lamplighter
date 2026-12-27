// The app's side of one source's link: it says hello, sends calls, and takes
// the service's lines one at a time, applying each to the store before
// whoever waited for it resumes.

import Foundation
import LinkRecords
import Ports

/// One source's link client. It holds at most one connection at a time.
///
/// It lives on the main actor with its store, so a line is applied in one step
/// and a caller never sees a store older than its own answer.
@MainActor public final class LinkClient {
    let store: Store
    private let transport: any LineTransport
    private let clock: any Clock
    private let log: any EventLog
    let role: LinkRole
    private let appVersion: String
    var connection: (any LineConnection)?
    /// Counts connections, so lines from one that ended are never taken.
    private var connectionCount = 0
    private var framer = LineFramer()
    private var book = CallBook()
    private var waiting: [Int: WaitingAnswer] = [:]
    /// What to do with an answer that comes after its call's time ran out.
    private var late: [Int: (Data) -> Void] = [:]
    private var timing: Task<Void, Never>?
    /// How many connections in a row ended in a breach. A change applied
    /// starts the count again.
    public internal(set) var breachesInARow = 0
    /// Whether the open connection's stream is open.
    var watching = false
    /// Where the store's follow-ups that concern the screens go: every screen
    /// reading again, and a deleted session.
    public var screensMustKnow: @MainActor (StoreFollowUp) -> Void = { _ in }
    /// Told after each line from the service is applied, with what in it
    /// may change a read's answer, so the source's read loader can send the
    /// reads it feeds again. A line that only moved told marks gives an
    /// empty list: the loader sees the marks in the store.
    public var arrived: @MainActor ([ReadArrival]) -> Void = { _ in }
    private var endWaiters: [EndWaiter] = []
    /// Why the last connection ended, for a waiter that comes after.
    private var lastEnding: LinkEnding?
    /// When the open connection was opened, on the clock's elapsed time, so
    /// the log can say how long it lasted.
    private var openedAt = 0.0
    /// When the open stream began catching up, until the service says it
    /// has. A catch-up that never ends shows in the log as this time.
    private var catchingUpSince: Double?

    /// Makes a client for a source of the role given, over the transport.
    public init(
        store: Store, transport: any LineTransport, clock: any Clock, log: any EventLog,
        role: LinkRole, appVersion: String
    ) {
        self.store = store
        self.transport = transport
        self.clock = clock
        self.log = log
        self.role = role
        self.appVersion = appVersion
    }

    /// Whether a connection is open.
    public var isConnected: Bool { connection != nil }

    /// Opens a connection to the socket and says hello.
    public func connect(path: String) async -> Connecting {
        guard connection == nil else { return .alreadyConnected }
        guard case .opened(let opened) = await transport.open(path: path) else {
            return .notOpened
        }
        connection = opened
        openedAt = clock.elapsed()
        lastEnding = nil
        connectionCount += 1
        framer = LineFramer()
        book = CallBook()
        let count = connectionCount
        Task { await self.readLines(from: opened, count: count) }
        let hello = LinkHelloParams(
            protocols: [1], client: ClientInfo(name: "app", version: appVersion))
        let answer = await call(Calls.linkHello, hello) { _ in }
        let greeting = await greeted(answer)
        guard greeting == .linked else { return greeting }
        let streamed = await startStream()
        if streamed == .linked {
            log.record(LogEvent("link_opened"))
        }
        return streamed
    }

    /// Sends a read and gives its answer. `apply` puts the answer into the
    /// store before this returns, and also when the answer comes after its
    /// time ran out.
    public func read<Params, Returns>(
        _ read: Call<Params, Returns>, _ params: Params,
        apply: @escaping @MainActor (Returns) -> Void
    ) async -> CallAnswer<Returns> {
        await call(read, params, apply: apply)
    }

    /// Ends the connection, closing its stream first so the service lets go
    /// of it at once.
    public func close() async {
        if watching, let connection,
            let line = wireLine(
                WireCall(
                    id: book.begin(Calls.watchClose.row.name, at: clock.elapsed()),
                    method: Calls.watchClose.row.name, params: WatchCloseParams()))
        {
            _ = await connection.send(line)
        }
        await end(.closedByApp)
    }

    /// Waits until the open connection ends, and says why. If no connection
    /// is open, it says why the last one ended at once. If the waiting task is
    /// cancelled first, it gives nil.
    public func waitForEnd() async -> LinkEnding? {
        guard connection != nil else { return lastEnding }
        let waiter = EndWaiter()
        endWaiters.append(waiter)
        return await waiter.value()
    }

    private func greeted(_ answer: CallAnswer<LinkHelloReturns>) async -> Connecting {
        switch answer {
        case .answered(let hello) where hello.role == role:
            framer.lineLimit = hello.limits.frameBytes
            store.applyHello(hello)
            return .linked
        case .answered(let hello):
            await end(.closedByApp)
            return .wrongRole(hello.role)
        case .refused(let refusal) where refusal.reason == "version_not_spoken":
            await end(.closedByApp)
            return .versionNotSpoken(refusal.message)
        default:
            // A refusal for any other reason, an answer that does not read and
            // a connection that closed first all count as no answer.
            await end(.closedByApp)
            return .noAnswer
        }
    }

    func call<Params, Returns>(
        _ call: Call<Params, Returns>, _ params: Params,
        apply: @escaping @MainActor (Returns) -> Void
    ) async -> CallAnswer<Returns> {
        await send(call.row.name, params, apply: apply)
    }

    /// Sends a call by its name with params of any shape. The act runner
    /// adds the fields every act carries this way.
    func send<Params: Encodable, Returns: Decodable & Sendable>(
        _ method: String, _ params: Params,
        apply: @escaping @MainActor (Returns) -> Void
    ) async -> CallAnswer<Returns> {
        guard let connection else { return .notLinked }
        let number = book.begin(method, at: clock.elapsed())
        guard let line = wireLine(WireCall(id: number, method: method, params: params)) else {
            return .notLinked
        }
        let slot = AnswerSlot<Returns>()
        let decode = { [log] (data: Data) in
            decodeAnswer(data, as: Returns.self, method: method, log: log)
        }
        waiting[number] = WaitingAnswer(
            answered: { data in
                let answer = decode(data)
                if case .answered(let returns) = answer { apply(returns) }
                slot.fill(answer)
            },
            unanswered: { slot.fill(.noAnswer) },
            late: { data in
                if case .answered(let returns) = decode(data) { apply(returns) }
            })
        startTiming()
        guard await connection.send(line) == .sent else {
            await end(.closed)
            return await slot.value()
        }
        return await slot.value()
    }

    /// Takes the connection's bytes until it ends, and each line in order.
    private func readLines(from opened: any LineConnection, count: Int) async {
        while case .bytes(let bytes) = await opened.receive() {
            guard connectionCount == count, connection != nil else { return }
            switch framer.take(bytes) {
            case .tooLong:
                await end(.lineTooLong)
                return
            case .lines(let lines):
                for line in lines where !take(line) {
                    await end(.breach)
                    return
                }
            }
        }
        if connectionCount == count {
            await end(.closed)
        }
    }

    /// Takes one line, and says whether it was one the link allows.
    private func take(_ line: [UInt8]) -> Bool {
        let data = Data(line)
        guard let head = try? JSONDecoder().decode(WireHead.self, from: data) else {
            return false
        }
        guard let number = head.id else {
            return takeMessage(head.method, data)
        }
        switch book.answer(number) {
        case .waited:
            waiting.removeValue(forKey: number)?.answered(data)
        case .late:
            late.removeValue(forKey: number)?(data)
        case .answeredBefore:
            break
        case .neverSent:
            return false
        }
        return true
    }

    /// Ends every call whose time ran out. Calls get their time in the order
    /// they are sent and the hello comes first, so the next one due is never
    /// earlier than the one this waits for.
    private func startTiming() {
        guard timing == nil else { return }
        timing = Task {
            while let due = book.nextDue {
                guard await clock.wait(seconds: max(0, due - clock.elapsed())) else { break }
                for overdue in book.overdue(at: clock.elapsed()) {
                    if let answer = waiting.removeValue(forKey: overdue.number) {
                        late[overdue.number] = answer.late
                        answer.unanswered()
                    }
                }
            }
            timing = nil
        }
    }

    func end(_ why: LinkEnding) async {
        guard let ended = connection else { return }
        connection = nil
        watching = false
        if why == .breach {
            breachesInARow += 1
        }
        lastEnding = why
        logEnd(why)
        store.applyConnectionLost()
        timing?.cancel()
        timing = nil
        let unanswered = waiting.values
        waiting = [:]
        late = [:]
        for answer in unanswered {
            answer.unanswered()
        }
        await ended.close()
        let waiters = endWaiters
        endWaiters = []
        for waiter in waiters {
            waiter.fill(why)
        }
    }
}

extension LinkClient {
    /// Notes that the stream opened and is catching up from the store's place.
    func beginCatchingUp() {
        catchingUpSince = clock.elapsed()
    }

    /// Writes how long the catch-up took, once the service says it is done.
    func logCaughtUp() {
        guard let since = catchingUpSince else { return }
        catchingUpSince = nil
        log.record(LogEvent("caught_up", [LogField("took", .seconds(clock.elapsed() - since))]))
    }

    /// Writes why a connection ended and how long it was open, so a drop of
    /// the link leaves a line in the Mac's log. A catch-up still going at the
    /// end says for how long, since a stuck one shows nowhere else.
    fileprivate func logEnd(_ why: LinkEnding) {
        let now = clock.elapsed()
        var fields = [
            LogField("why", .word(why.logWord)),
            LogField("open_for", .seconds(now - openedAt)),
        ]
        if let since = catchingUpSince {
            fields.append(LogField("catching_up_for", .seconds(now - since)))
        }
        catchingUpSince = nil
        log.record(LogEvent("link_ended", fields))
    }
}

/// What came of connecting.
public enum Connecting: Sendable, Equatable {
    /// The hello was answered by a service of the expected role.
    case linked
    /// Nothing took the connection.
    case notOpened
    /// No answer in time, an answer that did not read, a refusal for another
    /// reason, or the connection closed first.
    case noAnswer
    /// The service speaks another version of the link, and says so.
    case versionNotSpoken(MarkedText)
    /// The service has another role than this source expects. The
    /// connection was closed.
    case wrongRole(LinkRole)
    /// The stream was refused or its snapshot did not read: a breach. The
    /// connection was closed.
    case breach
    /// A connection is open already.
    case alreadyConnected
}

/// What came of a call.
public enum CallAnswer<Returns: Sendable>: Sendable {
    /// The service answered.
    case answered(Returns)
    /// The service refused, and says why.
    case refused(ErrorData)
    /// No answer came in time, or the connection ended first.
    case noAnswer
    /// The answer did not read. The log has the call's name and the fault.
    case notDecoded
    /// No connection is open.
    case notLinked

    /// The same answer with something else made of what it returns.
    func map<Other: Sendable>(_ change: (Returns) -> Other) -> CallAnswer<Other> {
        switch self {
        case .answered(let returns): .answered(change(returns))
        case .refused(let error): .refused(error)
        case .noAnswer: .noAnswer
        case .notDecoded: .notDecoded
        case .notLinked: .notLinked
        }
    }
}

/// Why a connection ended.
public enum LinkEnding: Sendable, Equatable {
    /// The service's side closed it.
    case closed
    /// The app closed it.
    case closedByApp
    /// The service sent a line longer than the limit.
    case lineTooLong
    /// The service sent a line the link does not allow.
    case breach

    /// The ending's word in the app's log.
    var logWord: String {
        switch self {
        case .closed: "closed"
        case .closedByApp: "closed_by_app"
        case .lineTooLong: "line_too_long"
        case .breach: "breach"
        }
    }
}

/// What to do with the answer to one call.
private struct WaitingAnswer {
    let answered: @MainActor (Data) -> Void
    let unanswered: @MainActor () -> Void
    let late: @MainActor (Data) -> Void
}

/// Where one call's answer is left for its caller, who may come to take it
/// before or after it arrives. A caller whose task is cancelled gets
/// `.noAnswer`, and a later answer is still applied to the store.
@MainActor private final class AnswerSlot<Returns: Sendable> {
    private let slot = Slot<CallAnswer<Returns>>()

    func fill(_ answer: CallAnswer<Returns>) {
        slot.fill(answer)
    }

    func value() async -> CallAnswer<Returns> {
        await slot.value() ?? .noAnswer
    }
}

/// Where the reason a connection ended is left for one waiter.
@MainActor private final class EndWaiter {
    private let slot = Slot<LinkEnding>()

    func fill(_ why: LinkEnding) {
        slot.fill(why)
    }

    func value() async -> LinkEnding? {
        await slot.value()
    }
}

/// A value filled once, for one task that may wait for it. The wait gives
/// nil if that task is cancelled first, so a stuck link never holds a test or
/// a screen for ever.
@MainActor private final class Slot<Value: Sendable> {
    private var filled: Value?
    private var cancelled = false
    private var waiter: CheckedContinuation<Value?, Never>?

    func fill(_ value: Value) {
        guard filled == nil, !cancelled else { return }
        filled = value
        waiter?.resume(returning: value)
        waiter = nil
    }

    func value() async -> Value? {
        if let filled { return filled }
        return await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                if Task.isCancelled {
                    continuation.resume(returning: nil)
                } else {
                    waiter = continuation
                }
            }
        } onCancel: {
            Task { @MainActor in self.cancel() }
        }
    }

    private func cancel() {
        cancelled = true
        waiter?.resume(returning: nil)
        waiter = nil
    }
}

/// Reads an answer as its call's result or refusal. A fault is logged with
/// the call's name and the kind of fault, never with a value from the link.
private func decodeAnswer<Returns: Decodable>(
    _ data: Data, as: Returns.Type, method: String, log: any EventLog
) -> CallAnswer<Returns> {
    do {
        let answer = try JSONDecoder().decode(WireAnswer<Returns>.self, from: data)
        if let result = answer.result { return .answered(result) }
        if let refusal = answer.error?.data { return .refused(refusal) }
        log.record(LogEvent("answer_not_decoded", [LogField("call", .word(method))]))
    } catch {
        log.record(
            LogEvent(
                "answer_not_decoded",
                [LogField("call", .word(method)), LogField("fault", .word(faultKind(error)))]))
    }
    return .notDecoded
}

/// The kind of a decoding fault, in the app's own words. A missing field is
/// named, since its name is the app's own record's.
private func faultKind(_ error: any Error) -> String {
    switch error as? DecodingError {
    case .keyNotFound(let key, _): "missing \(key.stringValue)"
    case .typeMismatch: "wrong type"
    case .valueNotFound: "missing value"
    case .dataCorrupted: "not readable"
    default: "unknown"
    }
}
