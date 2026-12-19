// The answers to the base reads, and to the acts whose results the store
// keeps. Each answer carries `at_pos`, the place of the log it was read at,
// and a row from it never overwrites one written from a newer place.

import LinkRecords

extension Store {
    /// A page of sessions.
    public func applyRead(_ page: SessionListReturns) {
        for session in page.sessions {
            applyReadSession(session, at: page.atPos)
        }
    }

    /// One session.
    public func applyRead(_ answer: SessionGetReturns) {
        applyReadSession(answer.session, at: answer.atPos)
    }

    /// The folders, which only this read tells, so the list is replaced.
    public func applyRead(_ answer: FolderListReturns) {
        folders = Dictionary(
            answer.folders.map { ($0.id, $0) }, uniquingKeysWith: { _, last in last })
    }

    /// What needs the owner. Until the stream has caught up it stays exactly
    /// the snapshot's.
    public func applyRead(_ answer: AttentionListReturns) {
        guard caughtUp || snapshotHead == nil else { return }
        attention = answer.entries
    }

    /// The waiting messages. Until the stream has caught up they stay exactly
    /// the snapshot's.
    public func applyRead(_ answer: SessionWaitingReturns) {
        guard caughtUp || snapshotHead == nil else { return }
        replaceWaiting(answer.messages, at: answer.atPos)
    }

    /// The operations.
    public func applyRead(_ answer: OperationListReturns) {
        for operation in answer.operations {
            operations[operation.id] = operation
        }
    }

    /// The status, and every collection's mark.
    public func applyRead(_ answer: StatusGetReturns) {
        status = answer.status
        toldMarks.merge(answer.revs) { _, told in told }
    }

    /// A page of notices.
    public func applyRead(_ answer: NoticeListReturns) {
        for notice in answer.notices {
            notices[notice.id] = notice
        }
    }

    /// The keys the service takes a signature from, and the proofs it takes.
    public func applyRead(_ answer: KeyListReturns) {
        enrolledKeys = answer.keys
        keyProofs = answer.proofs
    }

    /// The keys and the proofs after the owner took one out of the anchor.
    public func applyRead(_ answer: KeyTookReturns) {
        enrolledKeys = answer.keys
        keyProofs = answer.proofs
    }

    /// The key just enrolled, beside any already held.
    public func applyRead(_ answer: KeyEnrollReturns) {
        enrolledKeys = (enrolledKeys ?? []).filter { $0.id != answer.key.id } + [answer.key]
    }

    /// A session from a read: kept unless a newer place wrote it. A deletion
    /// after the read's place counts as newer, so the read cannot bring the
    /// session back.
    private func applyReadSession(_ session: Session, at place: Pos) {
        guard mayWrite(.session(session.id), at: place) else { return }
        sessions[session.id] = session
        noteWritten(.session(session.id), at: place)
    }
}
