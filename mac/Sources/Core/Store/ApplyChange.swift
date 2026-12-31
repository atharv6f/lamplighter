// The saved events after the snapshot: `watch.changes`, then
// `watch.caught_up`, and the moment a connection is lost.

import LinkRecords

extension Store {
    /// Applies each change of one saved event in order, then moves the applied
    /// place to the event's.
    @discardableResult
    public func applyChanges(_ event: WatchChangesParams) -> [StoreFollowUp] {
        var followUps: [StoreFollowUp] = []
        for change in event.changes {
            followUps += apply(change, at: event.pos)
        }
        appliedPlace = max(appliedPlace ?? event.pos, event.pos)
        return followUps
    }

    /// Notes that the stream reached the newest saved event.
    public func applyCaughtUp(_ message: WatchCaughtUpParams) {
        appliedPlace = message.pos
        caughtUp = true
    }

    /// Notes that the connection was lost. What is held stays to be drawn,
    /// but it is not current until the next connection catches up.
    public func applyConnectionLost() {
        caughtUp = false
    }

    private func apply(_ change: Change, at place: Pos) -> [StoreFollowUp] {
        switch change {
        case .session(let told):
            applySession(told.session, at: place)
        case .run(let told):
            if mayWrite(.run(told.run.id), at: place) {
                runs[told.run.id] = told.run
                noteWritten(.run(told.run.id), at: place)
            }
        case .item(let told):
            applyItem(told.item, of: told.session, at: place)
            if case .question(let question) = told.item {
                applyQuestionItem(question, at: place)
            }
            if case .reply(let reply) = told.item {
                newestReplies[told.session] = reply
            }
        case .notice(let told):
            return applyNotice(told.notice)
        case .sessionDeleted(let told):
            dropSession(told.session, at: place)
            return [.sessionDeleted(told.session)]
        case .unknown:
            break
        }
        return []
    }

    private func applySession(_ session: Session, at place: Pos) {
        guard mayWrite(.session(session.id), at: place) else { return }
        sessions[session.id] = session
        noteWritten(.session(session.id), at: place)
        guard session.question == nil, isAfterSnapshot(place) else { return }
        for question in openQuestions.values where question.session == session.id {
            closeQuestion(question.id, at: place)
        }
    }

    /// A question item opens the question while it has no ending, and closes it
    /// when it has one. One that replays from before the snapshot changes
    /// neither: the snapshot already said what is open.
    private func applyQuestionItem(_ question: Question, at place: Pos) {
        guard isAfterSnapshot(place), mayWrite(.question(question.id), at: place) else { return }
        if question.ending == nil {
            openQuestions[question.id] = question
            noteWritten(.question(question.id), at: place)
        } else {
            closeQuestion(question.id, at: place)
        }
    }

    /// Takes a question out of the open ones. Its place stays noted, so a slow
    /// read cannot put it back as open.
    private func closeQuestion(_ id: QuestionId, at place: Pos) {
        openQuestions[id] = nil
        noteWritten(.question(id), at: place)
    }

    /// A notice that a key was enrolled or removed changes the keys the
    /// service takes. The link client sends that read on the main source only.
    private func applyNotice(_ notice: Notice) -> [StoreFollowUp] {
        notices[notice.id] = notice
        let keysChanged = notice.noticeKind == .keyEnrolled || notice.noticeKind == .keyRemoved
        return keysChanged ? [.readAgain(Calls.keyList.row)] : []
    }

    /// The deletion's place stays noted for the session, so neither an older
    /// change nor a read made before the deletion brings it back.
    private func dropSession(_ id: SessionId, at place: Pos) {
        sessions[id] = nil
        noteWritten(.session(id), at: place)
        runs = runs.filter { $0.value.session != id }
        dropTimeline(of: id)
        newestReplies[id] = nil
        for question in openQuestions.values where question.session == id {
            closeQuestion(question.id, at: place)
        }
        waiting.removeAll { $0.session.id == id }
        placesInLine[id] = nil
    }

    private func isAfterSnapshot(_ place: Pos) -> Bool {
        place > (snapshotHead ?? Pos.min)
    }
}
