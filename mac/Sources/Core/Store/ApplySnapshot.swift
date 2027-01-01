// The snapshot `watch.open` answers with: what is open and waiting now, and
// the newest place of the event log as it was taken.

import LinkRecords

extension Store {
    /// Applies the snapshot of a new stream.
    ///
    /// A snapshot that starts over, or whose `head_pos` is before the place
    /// already applied, means the service's log is not the one this store was
    /// following, so everything is dropped first and every screen reads again.
    @discardableResult
    public func applySnapshot(_ snapshot: WatchOpenReturns) -> [StoreFollowUp] {
        var followUps: [StoreFollowUp] = []
        if snapshot.startOver || snapshot.headPos < (appliedPlace ?? snapshot.headPos) {
            dropEverything()
            followUps.append(.everyScreenReadsAgain)
        }
        // The end of the work on a comment may have been told while the link
        // was down. What still goes on is told again right after this.
        commentWork = [:]
        let head = snapshot.headPos
        snapshotHead = head
        status = snapshot.status
        attention = snapshot.attention
        openQuestions = Dictionary(
            snapshot.questions.map { ($0.id, $0) }, uniquingKeysWith: { _, last in last })
        for question in snapshot.questions {
            noteWritten(.question(question.id), at: head)
        }
        replaceWaiting(snapshot.waiting, at: head)
        toldMarks.merge(snapshot.revs) { _, told in told }
        if appliedPlace == nil {
            appliedPlace = head
        }
        return followUps
    }

    /// Replaces the waiting messages, and puts each one's session into the
    /// sessions: a session whose first message waits has had no change yet,
    /// and the side menu must show it at once.
    func replaceWaiting(_ messages: [WaitingMessage], at place: Pos) {
        waiting = messages
        for message in messages where mayWrite(.session(message.session.id), at: place) {
            sessions[message.session.id] = message.session
            noteWritten(.session(message.session.id), at: place)
        }
    }
}
