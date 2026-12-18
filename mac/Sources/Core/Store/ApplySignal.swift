// The signals of the stream: news of something that is not in the event log.
// A signal is not saved and may be missed, so most only replace one row, and
// `dropped` asks for everything a missed signal could have told.

import LinkRecords

extension Store {
    /// Applies one signal.
    @discardableResult
    public func applySignal(_ signal: Signal) -> [StoreFollowUp] {
        switch signal {
        case .status(let told):
            status = told.status
        case .collection(let told):
            toldMarks[told.name.rawValue] = told.rev
        case .queue(let told):
            placesInLine[told.session] = told.ahead
        case .waiting(let told):
            // A signal is as new as the stream, which has applied this place.
            replaceWaiting(told.messages, at: appliedPlace ?? Pos.min)
        case .operation(let told):
            operations[told.operation.id] = told.operation
        case .writing(let told):
            writing.apply(told)
        case .dropped:
            // A dropped `queue` signal is made good by the next one for its
            // session, so the line is not read.
            return [
                .readAgain(Calls.statusGet.row), .readAgain(Calls.operationList.row),
                .readAgain(Calls.sessionWaiting.row),
            ]
        case .unknown:
            break
        }
        return []
    }
}
