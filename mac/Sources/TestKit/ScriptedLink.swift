// A link that plays a fixture's service, for the trial app and the UI test.
// It has no behaviour of its own: every answer comes from the fixture, so it
// cannot drift from the service.

import Core
import Foundation
import LinkRecords
import Ports

/// A fake `LineTransport` whose far end answers from a fixture.
///
/// - `link.hello` gets the fixture's hello with the role `trial`, whatever
///   the fixture says, since the trial app closes any other role.
/// - `watch.open` gets a snapshot of the fixture's status, questions, entries
///   of what needs the owner and waiting messages, and the stream catches up
///   at once. With no status in the fixture it is never answered.
/// - A read gets the first of the fixture's `reads` with its name whose
///   params are all in the call's; else, for the reads that fill the store's
///   tables, the fixture's records; else no answer. A timeline comes in
///   pages of the hello's page length, cut as the service cuts them.
/// - Each act gets the next unused entry of `acts` with its name, then the
///   entry's stream messages; with none left, no answer.
public struct ScriptedLink: LineTransport {
    private let fixture: Fixture

    /// Makes a link that plays the fixture's service.
    public init(fixture: Fixture) {
        self.fixture = fixture
    }

    /// Opens a connection to the fixture's service, whatever the path.
    public func open(path: String) async -> TransportOpening {
        .opened(ScriptedConnection(fixture: fixture))
    }
}

actor ScriptedConnection: LineConnection {
    private let fixture: Fixture
    private let toApp = Mailbox<[UInt8]>()
    private var actsUsed: Set<Int> = []
    /// Every table is read at one place, the snapshot's.
    private let place: Pos = 1

    init(fixture: Fixture) {
        self.fixture = fixture
    }

    func send(_ bytes: [UInt8]) async -> Sent {
        guard !(await toApp.closed) else { return .closed }
        guard
            let call = try? JSONDecoder().decode(
                [String: Json].self, from: Data(bytes.dropLast())),
            case .int(let id) = call["id"], case .string(let method) = call["method"]
        else { return .sent }
        var params: [String: Json] = [:]
        if case .object(let given) = call["params"] {
            params = given
        }
        for line in answer(id: id, method: method, params: params) {
            await toApp.put(line)
        }
        return .sent
    }

    func receive() async -> Received {
        guard let bytes = await toApp.take() else { return .closed }
        return .bytes(bytes)
    }

    func close() async {
        await toApp.close()
    }

    /// The lines that answer one call, in order.
    private func answer(id: Int, method: String, params: [String: Json]) -> [[UInt8]] {
        switch method {
        case Calls.linkHello.row.name:
            return [resultLine(id, encodedJson(trialHello()))]
        case Calls.watchOpen.row.name:
            guard let snapshot = snapshot() else { return [] }
            return [
                resultLine(id, encodedJson(snapshot)),
                messageLine("watch.caught_up", encodedJson(WatchCaughtUpParams(pos: place))),
            ]
        default:
            break
        }
        if Calls.all.first(where: { $0.name == method })?.kind == .act {
            return actLines(id: id, method: method)
        }
        if let read = fixture.reads.first(where: { $0.method == method && fits($0, params) }) {
            return answerLines(id, read.answer)
        }
        return storeRead(method, params: params).map { [resultLine(id, $0)] } ?? []
    }

    private func trialHello() -> LinkHelloReturns {
        let hello = fixture.hello
        return LinkHelloReturns(
            protocol: hello.`protocol`, minor: hello.minor, role: .trial,
            capabilities: hello.capabilities, limits: hello.limits, owner: hello.owner,
            proofs: hello.proofs, codeRevision: hello.codeRevision)
    }

    private func snapshot() -> WatchOpenReturns? {
        let records = fixture.records
        guard let status = records.status else { return nil }
        return WatchOpenReturns(
            headPos: place, startOver: false, status: status, questions: records.questions,
            attention: records.attention, waiting: records.waiting, revs: [:])
    }

    private func actLines(id: Int, method: String) -> [[UInt8]] {
        let next = fixture.acts.indices.first {
            !actsUsed.contains($0) && fixture.acts[$0].method == method
        }
        guard let next else { return [] }
        actsUsed.insert(next)
        let act = fixture.acts[next]
        return answerLines(id, act.answer) + act.then.map { messageLine($0.method, $0.params) }
    }

    /// Whether every param the read names is the call's.
    private func fits(_ read: FixtureRead, _ params: [String: Json]) -> Bool {
        (read.params ?? [:]).allSatisfy { params[$0.key] == $0.value }
    }

    /// The answer to a read that fills one of the store's tables, from the
    /// fixture's records.
    private func storeRead(_ method: String, params: [String: Json]) -> Json? {
        let records = fixture.records
        let rev = Rev(rawValue: "fixture")
        switch method {
        case Calls.statusGet.row.name:
            return records.status.map {
                encodedJson(StatusGetReturns(status: $0, revs: [:], atPos: place))
            }
        case Calls.sessionList.row.name:
            return encodedJson(SessionListReturns(sessions: records.sessions, atPos: place))
        case Calls.folderList.row.name:
            return encodedJson(FolderListReturns(folders: records.folders, rev: rev, atPos: place))
        case Calls.attentionList.row.name:
            return encodedJson(
                AttentionListReturns(entries: records.attention, rev: rev, atPos: place))
        case Calls.sessionWaiting.row.name:
            return encodedJson(SessionWaitingReturns(messages: records.waiting, atPos: place))
        case Calls.operationList.row.name:
            return encodedJson(
                OperationListReturns(operations: records.operations, rev: rev, atPos: place))
        case Calls.noticeList.row.name:
            return encodedJson(NoticeListReturns(notices: records.notices, atPos: place))
        case Calls.keyList.row.name:
            return records.keys.map {
                encodedJson(KeyListReturns(keys: $0, anchors: [], proofs: [], atPos: place))
            }
        case Calls.sessionGet.row.name:
            return session(params).map { encodedJson(SessionGetReturns(session: $0, atPos: place)) }
        case Calls.sessionTimeline.row.name:
            return timeline(params)
        default:
            return nil
        }
    }

    private func session(_ params: [String: Json]) -> Session? {
        guard case .string(let id) = params["session"] else { return nil }
        return fixture.records.sessions.first { $0.id.rawValue == id }
    }

    /// A page of the fixture's timeline, cut as the service cuts it, so a
    /// long chat comes in pages that each fit in a line.
    private func timeline(_ params: [String: Json]) -> Json? {
        guard case .string(let id) = params["session"], let items = fixture.records.timelines[id]
        else { return nil }
        let limit: Int =
            if case .int(let asked) = params["limit"] {
                min(asked, fixture.hello.limits.page)
            } else {
                fixture.hello.limits.page
            }
        let places = timelinePage(params, of: items, limit: limit)
        let page = Array(items[places])
        let named = Set(page.compactMap(\.run))
        let runs = fixture.records.runs.filter { named.contains($0.id) }
        return encodedJson(
            SessionTimelineReturns(
                items: page, runs: runs,
                earlier: places.lowerBound > 0 ? Cursor(rawValue: "\(places.lowerBound)") : nil,
                atPos: place))
    }
}

/// The places of the page a timeline read asks for: the one that holds the
/// item asked `around`, with it in the middle; else the one that ends
/// before the place a `before` cursor gives; else the newest. A cursor is
/// the place of a page's first item, as the service writes it.
func timelinePage(_ params: [String: Json], of items: [Item], limit: Int) -> Range<Int> {
    let count = items.count
    if case .string(let around) = params["around"],
        let place = items.firstIndex(where: { $0.idText == around })
    {
        let start = max(0, min(place - limit / 2, count - limit))
        return start..<min(count, start + limit)
    }
    let end: Int =
        if case .string(let cursor) = params["before"], let before = Int(cursor) {
            min(before, count)
        } else {
            count
        }
    return max(0, end - limit)..<end
}

private func answerLines(_ id: Int, _ answer: FixtureAnswer) -> [[UInt8]] {
    switch answer {
    case .result(let result): [resultLine(id, result)]
    case .refused(let refusal): [refusalLine(id, refusal)]
    case .never: []
    }
}

private func resultLine(_ id: Int, _ result: Json) -> [UInt8] {
    line(.object(["jsonrpc": .string("2.0"), "id": .int(id), "result": result]))
}

private func refusalLine(_ id: Int, _ refusal: ErrorData) -> [UInt8] {
    let error: Json = .object([
        "code": .int(-32000), "message": .string(refusal.reason), "data": encodedJson(refusal),
    ])
    return line(.object(["jsonrpc": .string("2.0"), "id": .int(id), "error": error]))
}

private func messageLine(_ method: String, _ params: Json) -> [UInt8] {
    line(.object(["jsonrpc": .string("2.0"), "method": .string(method), "params": params]))
}

private func line(_ value: Json) -> [UInt8] {
    Array((try? JSONEncoder().encode(value)) ?? Data()) + [10]
}

private func encodedJson(_ value: some Encodable) -> Json {
    guard let data = try? JSONEncoder().encode(value),
        let json = try? JSONDecoder().decode(Json.self, from: data)
    else { return .null }
    return json
}
