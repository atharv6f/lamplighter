// The things a notification can be about, as the store holds them now.

import LinkRecords

/// One thing a notification can be about.
struct AlertThing: Hashable {
    /// What names it. Only an id, never the record: a record changes while the
    /// thing it is about stays the same one.
    enum Subject: Hashable {
        case question(QuestionId)
        /// An entry of what needs the owner, by its id.
        case entry(String)
        case run(RunId)
        /// What a check found, by its id.
        case finding(String)
        /// Safe mode, by when it began: each time is a new thing.
        case safeMode(since: String)
        case notice(ItemId)

        fileprivate var id: String {
            switch self {
            case .question(let id): id.rawValue
            case .entry(let id): id
            case .run(let id): id.rawValue
            case .finding(let id): id
            case .safeMode(let since): since
            case .notice(let id): id.rawValue
            }
        }
    }

    let kind: AlertKind
    let subject: Subject
    /// Whose it is. A click opens its page. It is no part of what makes two of
    /// them the same: a helper's question moves to the page of the chat it
    /// works for once the helper's session is read, and is told only once.
    let place: NeedsYouPlace

    static func == (left: AlertThing, right: AlertThing) -> Bool {
        left.kind == right.kind && left.subject == right.subject
    }

    func hash(into hasher: inout Hasher) {
        hasher.combine(kind)
        hasher.combine(subject)
    }

    /// An order for things found together, so the same arrivals always raise
    /// the same notifications in the same order.
    static func inOrder(_ left: AlertThing, _ right: AlertThing) -> Bool {
        let leftKind = AlertKind.allCases.firstIndex(of: left.kind) ?? 0
        let rightKind = AlertKind.allCases.firstIndex(of: right.kind) ?? 0
        return (leftKind, left.subject.id) < (rightKind, right.subject.id)
    }
}

/// The things there are to tell the owner now, each of a kind that raises a
/// notification.
@MainActor func alertThings(in store: Store, seenNotices: Set<ItemId>) -> [AlertThing] {
    var things = store.openQuestions.values.map {
        AlertThing(
            kind: .question, subject: .question($0.id), place: needsYouPlace(of: $0, in: store))
    }
    things += store.attention.compactMap { waiting($0, in: store) }
    things += store.runs.values.compactMap(ended)
    if let status = store.status, status.state == .safeMode {
        let since = status.safeMode?.since.text ?? ""
        things.append(
            AlertThing(kind: .safeMode, subject: .safeMode(since: since), place: .status))
    }
    for notice in store.notices.values where !seenNotices.contains(notice.id) {
        if notice.noticeKind == .keyEnrolled || notice.noticeKind == .keyRemoved {
            things.append(
                AlertThing(kind: .keyChanged, subject: .notice(notice.id), place: .status))
        }
    }
    return things
}

/// What the checks among the jobs found, each with the chat it is told in.
func findings(in jobs: [Job]) -> [AlertThing] {
    jobs.flatMap { job in
        (job.watch?.found ?? []).compactMap { finding in
            job.fromChat.map {
                AlertThing(kind: .found, subject: .finding(finding.id), place: .chat($0))
            }
        }
    }
}

/// What the service lists as waiting beyond the open questions: something
/// Lamplighter asked that only the owner knows, and an account a job waits
/// for.
@MainActor private func waiting(_ entry: AttentionEntry, in store: Store) -> AlertThing? {
    let place = needsYouPlace(of: entry, in: store)
    if entry.kind == .choice {
        return AlertThing(kind: .question, subject: .entry(entry.id), place: place)
    }
    if entry.kind == .signInEnding, entry.connector != nil,
        entry.holdsUp?.contains(where: { $0.job != nil }) == true
    {
        return AlertThing(kind: .jobTrouble, subject: .entry(entry.id), place: place)
    }
    return nil
}

/// What a run that ended is worth telling, if anything.
private func ended(_ run: Run) -> AlertThing? {
    guard run.state == .ended, !run.seen else { return nil }
    if let job = run.job {
        // A rehearsal does nothing in the world, and no job waits for it.
        guard !job.rehearsal else { return nil }
        let kind: AlertKind
        if run.failed {
            kind = .jobTrouble
        } else if run.trigger == .job, run.reason == .done,
            run.jobEnding?.ending != .nothingNew
        {
            kind = .jobNews
        } else {
            return nil
        }
        return AlertThing(kind: kind, subject: .run(run.id), place: .job(job.job))
    }
    guard run.trigger == .message, run.reason == .done, run.tookLong else { return nil }
    return AlertThing(kind: .longAnswer, subject: .run(run.id), place: .chat(run.session))
}

extension Run {
    /// Whether it ended as failed, its check failed, or it said itself that
    /// it couldn't finish. All are known only once it ended.
    fileprivate var failed: Bool {
        reason == .failed || verdict?.outcome == .fail
            || jobEnding?.ending == .couldNotFinish
    }

    /// Whether the owner has likely turned to something else by its end: a
    /// minute is longer than anyone looks at an answer being written.
    fileprivate var tookLong: Bool {
        guard let endedAt else { return false }
        return endedAt.date.timeIntervalSince(startedAt.date) >= 60
    }
}
