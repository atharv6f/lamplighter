// What needs the owner now, as the group at the top of the side menu lists
// it: one line for each chat, job or account that waits, under its own name,
// however many things it asks. The menu bar counts these lines too, so every
// place that says something waits says the same.

import Foundation
import LinkRecords
import Words

/// The chat, the job or the account that waits, whose page has the answer.
public enum NeedsYouPlace: Sendable, Hashable {
    case chat(SessionId)
    case job(JobId)
    /// An account, by the name of its connector.
    case account(String)
    /// None of them: something this app does not know, which names no chat.
    case status

    /// Its page.
    public var page: Route {
        switch self {
        case .chat(let session): .chat(session)
        case .job(let job): .job(job)
        case .account(let server): .connector(server: server)
        case .status: .status
        }
    }
}

/// One line of the group.
public struct NeedsYouRow: Sendable, Equatable {
    /// What waits.
    public let place: NeedsYouPlace
    /// Its own name.
    public let name: SideChatName
    /// What it needs: the first of the things it asks.
    public let need: NeedsYouText
    /// That thing, as the service lists it.
    public let entry: AttentionEntry
}

/// What needs the owner now, a row for each place, the most urgent first.
@MainActor public func needsYouRows(_ store: Store, now: Date) -> [NeedsYouRow] {
    var listed: Set<NeedsYouPlace> = []
    return needsYouNow(store.attention, now: now).compactMap { entry in
        let place = needsYouPlace(of: entry, in: store)
        guard listed.insert(place).inserted else { return nil }
        return NeedsYouRow(
            place: place, name: needsYouName(of: place, account: entry.account, in: store),
            need: needsYouText(entry, in: store),
            entry: entry)
    }
}

/// The entries that need the owner now, the most urgent first: what stops a
/// chat, a job or an account, the longest stopped first, and then what a run
/// that ended left, the newest first.
func needsYouNow(_ entries: [AttentionEntry], now: Date) -> [AttentionEntry] {
    let waiting = entries.filter { needsTheOwner($0, now: now) && !isPutOff($0, now: now) }
    let stopped = waiting.filter { !isLeftByARun($0) }
    let left = waiting.filter(isLeftByARun)
    return stopped.sorted { ($0.since.date, $0.id) < ($1.since.date, $1.id) }
        + left.sorted { ($0.since.date, $0.id) > ($1.since.date, $1.id) }
}

/// Whether something stays stuck or goes wrong for the owner without them. A
/// kind this app does not know does, since it may be urgent.
private func needsTheOwner(_ entry: AttentionEntry, now: Date) -> Bool {
    switch entry.kind {
    // Each of these waits on a page of its own, and nothing is stopped by it.
    case .uncheckedRun, .candidateReady, .heldFact: false
    // The service lists a sign-in a week before it ends, while all still works.
    case .signInEnding:
        entry.holdsUp?.isEmpty == false || entry.due.map { $0.date <= now } ?? true
    default: true
    }
}

/// Whether the owner put it off and its time has not come.
func isPutOff(_ entry: AttentionEntry, now: Date) -> Bool {
    entry.putOffUntil.map { $0.date > now } ?? false
}

private func isLeftByARun(_ entry: AttentionEntry) -> Bool {
    [.failedRun, .unfinishedRun, .yoursToDo].contains(entry.kind)
}

/// Where an entry is answered. What a helper asks is on the page of the chat
/// it works for, and what a job's run asks is on the job's page.
@MainActor func needsYouPlace(of entry: AttentionEntry, in store: Store) -> NeedsYouPlace {
    if let server = entry.connector { return .account(server) }
    let asked = entry.question.flatMap { store.openQuestions[$0] }
    if let job = entry.job ?? asked?.job?.job { return .job(job) }
    return entry.session.map { needsYouPlace(of: $0, in: store) } ?? .status
}

/// Where a question is answered, by the same rule.
@MainActor func needsYouPlace(of question: Question, in store: Store) -> NeedsYouPlace {
    question.job.map { .job($0.job) } ?? needsYouPlace(of: question.session, in: store)
}

@MainActor private func needsYouPlace(
    of session: SessionId, in store: Store
) -> NeedsYouPlace {
    let held = store.sessions[session]
    let chat = held?.sessionKind == .helper ? held?.parent ?? session : session
    if let own = store.sessions[chat], own.sessionKind == .job, let job = own.job {
        return .job(job.job)
    }
    return .chat(chat)
}

/// The place's own name. `account` is what the owner calls the account, when
/// it is one.
@MainActor func needsYouName(
    of place: NeedsYouPlace, account: String?, in store: Store
) -> SideChatName {
    switch place {
    case .chat(let session): store.sessions[session].map(chatName) ?? .unnamed
    case .job(let job): .named(jobsName(job))
    case .account(let server): .named(RecordText(account ?? ToolNames.readable(server)))
    case .status: .named(RecordText(NeedsYouWords.lamplighter.text))
    }
}
