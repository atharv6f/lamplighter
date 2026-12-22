// The stream of one connection: `watch.open` and its snapshot, the three
// messages that follow, the breach rule, and what the store asks for after
// an arrival.

import Foundation
import LinkRecords

extension LinkClient {
    /// Opens the stream when the service offers one. A source with no stream
    /// reads its status with its base reads instead.
    ///
    /// After three breaches in a row, connecting from the same place would
    /// fail for ever, so the store is dropped and the stream starts from now.
    func startStream() async -> Connecting {
        guard store.facts?.offers("watch") == true else { return .linked }
        var after = store.appliedPlace
        if breachesInARow >= Limits.breachesInARow {
            store.dropEverything()
            store.readAgainAfterBreaches = true
            screensMustKnow(.everyScreenReadsAgain)
            after = nil
        }
        let answer = await call(Calls.watchOpen, WatchOpenParams(afterPos: after)) {
            [weak self] snapshot in
            // Begun as the snapshot is applied, in line order, so a caught-up
            // message right behind it always finds the catch-up begun.
            self?.beginCatchingUp()
            self?.follow(self?.store.applySnapshot(snapshot) ?? [])
            self?.arrived([])
        }
        switch answer {
        case .answered:
            watching = true
            return .linked
        case .refused, .notDecoded:
            await end(.breach)
            return .breach
        case .noAnswer, .notLinked:
            await end(.closedByApp)
            return .noAnswer
        }
    }

    /// Closes the stream and keeps the connection, when the Mac is going to
    /// sleep. Changes are read from the store's place when it wakes.
    public func stopWatching() async {
        guard watching else { return }
        watching = false
        _ = await call(Calls.watchClose, WatchCloseParams()) { _ in }
    }

    /// Takes a message from the service, one of the three stream messages the
    /// contract's `message` section names, and says whether the link allows
    /// it. A message of a known method that does not read is a breach, and
    /// none of it is applied: a change skipped would leave an old record on
    /// screen that looks current. A message of any other method is ignored.
    func takeMessage(_ method: String?, _ data: Data) -> Bool {
        switch method {
        case "watch.changes":
            guard let event = params(WatchChangesParams.self, data) else { return false }
            follow(store.applyChanges(event))
            if !event.changes.isEmpty {
                breachesInARow = 0
            }
            arrived(event.changes.compactMap(\.arrival))
        case "watch.caught_up":
            guard let caughtUp = params(WatchCaughtUpParams.self, data) else { return false }
            store.applyCaughtUp(caughtUp)
            logCaughtUp()
        case "watch.signal":
            guard let signal = params(WatchSignalParams.self, data) else { return false }
            follow(store.applySignal(signal.signal))
            if case .status = signal.signal {
                arrived([.statusSignal])
            } else {
                arrived([])
            }
        default:
            break
        }
        return true
    }

    /// Does what the store asked for after an arrival.
    func follow(_ followUps: [StoreFollowUp]) {
        for followUp in followUps {
            guard case .readAgain(let row) = followUp else {
                screensMustKnow(followUp)
                continue
            }
            guard store.facts?.offers(row.capability) == true else { continue }
            Task { await readAgain(row) }
        }
    }

    private func readAgain(_ row: CallRow) async {
        switch row.name {
        case Calls.statusGet.row.name:
            _ = await call(Calls.statusGet, StatusGetParams()) { [weak self] in
                self?.store.applyRead($0)
                // The answer tells every collection's mark.
                self?.arrived([])
            }
        case Calls.operationList.row.name:
            _ = await call(Calls.operationList, OperationListParams()) { [store] in
                store.applyRead($0)
            }
        case Calls.sessionWaiting.row.name:
            _ = await call(Calls.sessionWaiting, SessionWaitingParams()) { [store] in
                store.applyRead($0)
            }
        case Calls.keyList.row.name where role == LinkRole(rawValue: "service"):
            // The signing key signs only for the main source.
            _ = await call(Calls.keyList, KeyListParams()) { [store] in store.applyRead($0) }
        default:
            break
        }
    }
}

/// A message's params, or nil when they do not read.
private func params<Params: Decodable>(_: Params.Type, _ data: Data) -> Params? {
    try? JSONDecoder().decode(WireMessage<Params>.self, from: data).params
}

/// A message from the service, read once its method is known.
private struct WireMessage<Params: Decodable>: Decodable {
    let params: Params
}

extension Change {
    /// What the change may move in a read's answer, or nil.
    fileprivate var arrival: ReadArrival? {
        switch self {
        case .run(let change): .run(change.run)
        case .item(let change): .item(change.item, in: change.session)
        case .notice(let change): .notice(change.notice)
        case .session, .sessionDeleted, .unknown: nil
        }
    }
}
