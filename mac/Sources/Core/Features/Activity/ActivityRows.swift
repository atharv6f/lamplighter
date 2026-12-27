// One row of the Activity page: what is asked, why, who asks and since when,
// and the button that takes the owner to the answer.

import Foundation
import LinkRecords
import Words

/// One thing that needs the owner.
public struct ActivityRow: Sendable, Equatable, Identifiable {
    /// What the service says of it.
    public let entry: AttentionEntry
    /// What it asks or tells.
    public let title: ActivityRowTitle
    /// Why, in a line under it, when there is more to say.
    public let detail: ActivityRowDetail?
    /// Who asks: "Job: Shared spending".
    public let from: JobsLine
    /// Since when, after who asks: ", since 9:12 AM". It is apart, so that a
    /// long name is cut and not the time.
    public let since: AppWords?
    /// When it is back, for a thing the owner put off.
    public let back: AppWords?
    /// The button.
    public let answer: ActivityAnswer

    /// The entry's id, which stays the same while it needs the owner.
    public var id: String { entry.id }
}

/// A row's title.
public enum ActivityRowTitle: Sendable, Equatable {
    /// An open question, as its card asks it.
    case question(QuestionHeading)
    /// The app's words, with the names in them.
    case line(JobsLine)
    /// The service's own line, for a kind this app does not know.
    case marked(MarkedText)
}

/// The line under a row's title.
public enum ActivityRowDetail: Sendable, Equatable {
    /// The app's words, with a record's own in them.
    case line(JobsLine)
    /// What a question would send, change or run, or how a run ended.
    case marked(MarkedText)
}

/// Where the owner answers, with the button's words.
public enum ActivityAnswer: Sendable, Equatable {
    /// On this page, with what the answer needs: a question's card, or a
    /// run's result.
    case here(AppWords)
    /// On the page that holds it.
    case page(Route, AppWords)
}

/// The store, asked what each entry is about.
@MainActor struct ActivityRowNames {
    let store: Store
    let now: Date
    let zone: DrawingZone

    func row(_ entry: AttentionEntry) -> ActivityRow {
        let question = entry.question.flatMap { store.openQuestions[$0] }
        return ActivityRow(
            entry: entry, title: title(entry, question), detail: detail(entry, question),
            from: who(entry, question),
            // The service counts a sign-in from a week before it ends, which
            // would read as if it had stopped then. Only what waits for one
            // stopped.
            since: entry.kind == .signInEnding && entry.holdsUp == nil
                ? nil : ActivityWords.since + activityMoment(entry.since.date, now: now, in: zone),
            back: isPutOff(entry, now: now) ? back(entry) : nil,
            answer: answer(entry, question))
    }

    /// The folder of the chat it came from.
    func folder(_ entry: AttentionEntry) -> Folder? {
        entry.session.flatMap { store.sessions[$0]?.folder }.flatMap { store.folders[$0] }
    }

    private func title(_ entry: AttentionEntry, _ question: Question?) -> ActivityRowTitle {
        if let question { return .question(question.heading) }
        let job = entry.job.map { JobsLine([.record(jobsName($0))]) }
        switch entry.kind {
        case .failedRun:
            return .line(
                job.map { $0 + ActivityWords.jobFailed } ?? JobsLine(ActivityWords.runFailed))
        case .unfinishedRun:
            return .line((job ?? JobsLine(ActivityWords.aJob)) + ActivityWords.jobUnfinished)
        case .uncheckedRun:
            return .line(JobsLine(ActivityWords.checkTheResult))
        case .candidateReady:
            return .line(JobsLine(ActivityWords.lookAtChange))
        case .heldFact:
            return .line(JobsLine(ActivityWords.keepFact))
        case .connectorHeldBack:
            return .line(JobsLine(ActivityWords.lookAt) + server(entry) + ActivityWords.again)
        case .signInEnding:
            return .line(JobsLine(ActivityWords.signInTo) + server(entry) + ActivityWords.again)
        case .keptMessage:
            return .line(JobsLine(ActivityWords.messageKept))
        default:
            return .marked(entry.line)
        }
    }

    private func detail(_ entry: AttentionEntry, _ question: Question?) -> ActivityRowDetail? {
        if let question { return asked(question) }
        switch entry.kind {
        case .failedRun, .unfinishedRun, .heldFact: return entry.said.map { .marked($0) }
        case .uncheckedRun: return .line(JobsLine(ActivityWords.couldNotTell))
        case .connectorHeldBack: return .line(JobsLine(ActivityWords.heldBackWhy))
        case .signInEnding: return signInDetail(entry)
        default: return nil
        }
    }

    /// What the call would send, change or run, for a question whose title
    /// doesn't say it: the longest thing it was given, since the short ones
    /// are names and switches.
    private func asked(_ question: Question) -> ActivityRowDetail? {
        guard case .harness = question.heading else { return nil }
        return question.arguments.max { $0.value.text.count < $1.value.text.count }
            .map { .marked($0.value) }
    }

    private func signInDetail(_ entry: AttentionEntry) -> ActivityRowDetail? {
        if let held = entry.holdsUp, !held.isEmpty { return .line(waiting(held)) }
        guard let due = entry.due else { return nil }
        guard due.date > now else { return .line(JobsLine(ActivityWords.signInEnded)) }
        return .line(
            JobsLine(
                ActivityWords.signInEnds + activityDueInSentence(due.date, now: now, in: zone)))
    }

    /// "Morning mail is waiting", or "Morning mail, Lisbon trip and 2 more
    /// are waiting". A chat the app has not read is one of the others.
    private func waiting(_ held: [HeldUp]) -> JobsLine {
        let names = held.compactMap(name).prefix(2)
        let others = held.count - names.count
        guard !names.isEmpty else { return JobsLine(ActivityWords.workWaits(held.count)) }
        let last = others == 0 ? names.last : JobsLine(ActivityWords.more(others))
        let first = others == 0 ? names.dropLast() : names
        guard let last, !first.isEmpty else { return names[0] + ActivityWords.isWaiting }
        return JobsLine.joined(Array(first), separator: ActivityWords.comma)
            + ActivityWords.and + last + ActivityWords.areWaiting
    }

    private func name(_ held: HeldUp) -> JobsLine? {
        if let job = held.job { return JobsLine([.record(jobsName(job.job))]) }
        return held.session.flatMap { store.sessions[$0] }.map { activityChatName($0) }
    }

    /// "Job: Shared spending", "Chat: Invoices for 2026", or what kind of
    /// thing it is.
    private func who(_ entry: AttentionEntry, _ question: Question?) -> JobsLine {
        if let job = entry.job ?? question?.job?.job {
            return JobsLine(ActivityWords.fromJob) + JobsLine([.record(jobsName(job))])
        }
        if let session = entry.session.flatMap({ store.sessions[$0] }) {
            return JobsLine(ActivityWords.fromChat) + activityChatName(session)
        }
        switch entry.kind {
        case .heldFact: return JobsLine(ActivityWords.memory)
        case .candidateReady: return JobsLine(ActivityWords.improvement)
        case .connectorHeldBack, .signInEnding: return JobsLine(ActivityWords.connection)
        default: return JobsLine(ActivityWords.aChat)
        }
    }

    private func back(_ entry: AttentionEntry) -> AppWords? {
        entry.putOffUntil.map {
            ActivityWords.back + activityDueInSentence($0.date, now: now, in: zone)
        }
    }

    private func answer(_ entry: AttentionEntry, _ question: Question?) -> ActivityAnswer {
        switch entry.kind {
        case .question where question != nil: return .here(ActivityWords.answer)
        case .failedRun, .unfinishedRun, .uncheckedRun:
            if entry.run != nil { return .here(ActivityWords.open) }
        case .candidateReady:
            return .page(entry.candidate.map { .candidate($0) } ?? .improvement, ActivityWords.look)
        case .heldFact:
            return .page(entry.memory.map { .memoryFact($0) } ?? .memory, ActivityWords.look)
        case .connectorHeldBack:
            return .page(connection(entry), ActivityWords.look)
        case .signInEnding:
            return .page(connection(entry), ActivityWords.signIn)
        default: break
        }
        return .page(entry.session.map { .chat($0) } ?? .status, ActivityWords.open)
    }

    private func connection(_ entry: AttentionEntry) -> Route {
        entry.connector.map { .connector(server: $0) } ?? .connections
    }

    private func server(_ entry: AttentionEntry) -> JobsLine {
        let app = entry.connector.map { ToolNames.readable(serviceOfAccount($0)) }
        return JobsLine([.record(RecordText(app ?? ""))])
    }
}

/// A chat's name, else its job's, or its first words while it has none.
@MainActor func activityChatName(_ session: Session) -> JobsLine {
    if session.name == nil, let job = session.job {
        return JobsLine([.record(jobsName(job.job))])
    }
    if let name = session.name ?? session.firstWords?.text {
        return JobsLine([.record(RecordText(name))])
    }
    return JobsLine(ActivityWords.unnamed)
}
