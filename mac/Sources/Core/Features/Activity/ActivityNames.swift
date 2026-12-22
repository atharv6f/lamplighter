// What a card is about, from the store: a job's name, a chat's name or its
// first words, what kind of thing it is, the run its stop control stops, and
// where it opens. The board's answer gives ids; the store, which the stream
// keeps current, names them.

import LinkRecords
import Words

/// The store, asked what the board's ids are.
@MainActor struct ActivityNames {
    let store: Store

    /// A job's id names a job's card; otherwise the chat's name, or its first
    /// words while it has none.
    func title(job: JobId?, session: SessionId?) -> ActivityName {
        if let job { return .record(RecordText(job.rawValue)) }
        guard let session = session.flatMap({ store.sessions[$0] }) else {
            return .words(ActivityWords.unnamed)
        }
        if let name = session.name { return .record(RecordText(name)) }
        if let words = session.firstWords { return .firstWords(words) }
        return .words(ActivityWords.unnamed)
    }

    /// What needs the owner, named by its job or its chat, else by the
    /// connector it is about, else by what kind of thing it is.
    func title(of entry: AttentionEntry, question: Question?) -> ActivityName {
        let job = entry.job ?? question?.job?.job
        let session = entry.session ?? question?.session
        if job != nil || session.flatMap({ store.sessions[$0] }) != nil {
            return title(job: job, session: session)
        }
        if let connector = entry.connector { return .record(RecordText(connector)) }
        return .words(ActivityWords.attentionTitle[entry.kind] ?? ActivityWords.somethingWaits)
    }

    /// "Job" or "Job, private" for a job's card, else what the session is,
    /// with ", private" for a private one.
    func kind(job: JobName?, session: SessionId?) -> ShownValue {
        if let job { return .words(activityJobKind(job)) }
        guard let session = session.flatMap({ store.sessions[$0] }) else {
            return .words(ActivityWords.sessionKind.words[.chat] ?? "")
        }
        return privately(ActivityWords.sessionKind.shown(session.sessionKind), session.private)
    }

    /// What a thing that needs the owner is: its job's or its session's
    /// kind, else the kind of the entry itself.
    func kind(of entry: AttentionEntry, question: Question?) -> ShownValue {
        if let job = question?.job { return .words(activityJobKind(job)) }
        if entry.job != nil { return .words(ActivityWords.job) }
        if let session = entry.session, store.sessions[session] != nil {
            return kind(job: nil, session: session)
        }
        return ActivityWords.attentionKind.shown(entry.kind)
    }

    /// What a done run was: its job, or its chat, private or not.
    func kind(of run: Run) -> ShownValue {
        if let job = run.job { return .words(activityJobKind(job)) }
        guard let session = store.sessions[run.session] else {
            return privately(.words(ActivityWords.sessionKind.words[.chat] ?? ""), run.private)
        }
        return privately(ActivityWords.sessionKind.shown(session.sessionKind), run.private)
    }

    /// The run a running card stops: the session's open run, as the stream
    /// last told it. None when the store does not hold the session working.
    func stop(_ session: SessionId) -> ActivityStop? {
        guard let held = store.sessions[session], let run = held.run,
            store.runs[run]?.state != .ended
        else { return nil }
        return ActivityStop(session: session, run: run)
    }

    /// Where a thing that needs the owner opens. A job's question is
    /// answered on its own page above the board, and only while it is
    /// still open: once it closed, its card opens the chat, which shows how
    /// it ended. A job's failed run opens its job, unless the jobs in force
    /// are known and the job is not one of them: a removed job has no page,
    /// so its run opens in the drawer, which can mark it as seen.
    func opening(of entry: AttentionEntry, question: Question?, jobsInForce: Set<JobId>?)
        -> ActivityOpening
    {
        switch entry.kind {
        case .question:
            if let question, question.job != nil { return .question(question.id) }
        case .failedRun:
            if let job = entry.job, jobsInForce?.contains(job) != false {
                return .route(.job(job))
            }
            if entry.job != nil, let run = entry.run { return .unchecked(run) }
        case .uncheckedRun:
            if let run = entry.run { return .unchecked(run) }
        case .candidateReady:
            return .route(entry.candidate.map { .candidate($0) } ?? .improvement)
        case .heldFact:
            return .route(entry.memory.map { .memoryFact($0) } ?? .memory)
        case .connectorHeldBack, .signInEnding:
            return .route(entry.connector.map { .connector(server: $0) } ?? .connections)
        default:
            break
        }
        return entry.session.map { .route(.chat($0)) } ?? .nothing
    }

    private func privately(_ kind: ShownValue, _ isPrivate: Bool) -> ShownValue {
        guard isPrivate, case .words(let words) = kind else { return kind }
        return .words(words + ActivityWords.privateMark)
    }
}
