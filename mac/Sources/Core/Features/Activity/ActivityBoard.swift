// The board of "Activity": five columns, each a list of cards, all from one
// `activity.board` answer, so the columns agree with each other. A card's
// column is what the record says; nothing here moves a card. The store
// only names what a card is about and says whether a question is still open.

import Foundation
import LinkRecords
import Words

/// The board's five columns, left to right.
public enum ActivityColumnKind: Sendable, Hashable, CaseIterable {
    case upNext, running, needsYou, done, didNotRun
}

/// What the board draws.
public enum ActivityBoardState: Sendable, Equatable {
    /// The board was asked for and has not come.
    case loading
    /// It could not be read; "Try again" asks again.
    case failed
    /// The five columns.
    case columns([ActivityColumn])
}

/// One column: its kind, its cards in the service's order.
public struct ActivityColumn: Sendable, Equatable {
    /// Which column.
    public let kind: ActivityColumnKind
    /// Its cards.
    public let cards: [ActivityBoardCard]
}

/// One card of the board.
public struct ActivityBoardCard: Sendable, Equatable, Identifiable {
    /// Stays the same while the card shows the same thing.
    public let id: String
    /// What it is about: a job, a chat.
    public let title: ActivityName
    /// One line: when it is due, its step, its question, how its check went.
    public let line: ActivityLine
    /// The dot before the line, when the card has one.
    public let mark: ActivityMark?
    /// The flag of a pass worth a second look, with why.
    public let flag: ActivityFlag?
    /// The foot: what it is and when.
    public let foot: ActivityFoot
    /// What pressing the card opens.
    public let opens: ActivityOpening
    /// For a running card: the run its stop control stops.
    public let stops: ActivityStop?
}

/// The flag on a pass worth a second look. The words alone beside
/// "Verified" read as a contradiction, so the flag always says why.
public struct ActivityFlag: Sendable, Equatable {
    /// "Worth a second look".
    public let words: AppWords
    /// Why: "First run since a change", or "Ran late, and 1 more".
    public let why: [ActivityPiece]
}

/// What a card or a row is about, as its title.
public enum ActivityName: Sendable, Equatable {
    /// A name the service gave: a job's, a chat's.
    case record(RecordText)
    /// A chat with no name yet: the start of its first message.
    case firstWords(MarkedText)
    /// The app's own words.
    case words(AppWords)
}

/// A card's line.
public enum ActivityLine: Sendable, Equatable {
    /// The app's own words, with any value this app does not know.
    case said([ActivityPiece])
    /// A line the service wrote.
    case marked(MarkedText)
    /// An open question, as its card in the chat asks it: "Save this file?
    /// spoon-note.txt". The service's own line for it is the harness's
    /// summary, written for the terminal and the phone, which names the
    /// tool and the rule and lists every argument.
    case question(QuestionHeading)

    /// A line of the app's own words only.
    static func words(_ words: AppWords) -> ActivityLine {
        .said([.words(words)])
    }
}

/// A piece of a line the app says: its own words, or a value of the record
/// this app does not know, drawn as its own text.
public enum ActivityPiece: Sendable, Equatable {
    case words(AppWords)
    case value(RecordText)
}

/// The dot before a card's line. Each says the same as the line's words.
public enum ActivityMark: Sendable, Equatable {
    /// A pass whose check verifies.
    case pass
    /// A pass whose check shows only that nothing obvious went wrong.
    case light
    /// Failed.
    case fail
    /// Not checked, or skipped.
    case unknown
    /// Waits for the owner.
    case needs
    /// Working now.
    case work
    /// Still to come.
    case idle
}

/// A card's foot: what it is, a value this app does not know drawn as its
/// own text, then when.
public struct ActivityFoot: Sendable, Equatable {
    /// What it is: "Chat", "Job, private".
    public let kind: ShownValue
    /// When, and how: "by 14:38", "06:14". Empty when nothing is said.
    public let when: AppWords
}

/// What a card opens.
public enum ActivityOpening: Sendable, Equatable {
    /// Another page.
    case route(Route)
    /// The drawer of a job that is due next.
    case dueTime(DueTime)
    /// The drawer of a run that could not be checked.
    case unchecked(RunId)
    /// The drawer of a job's run at work, with its details.
    case running(ActivityStop)
    /// A job's question, answered on its own page above the board.
    case question(QuestionId)
    /// Nothing: the card is not a control.
    case nothing
}

/// The run a running card's stop control stops, as the owner saw it working.
public struct ActivityStop: Sendable, Hashable {
    /// The session.
    public let session: SessionId
    /// Its run.
    public let run: RunId
}

/// The board for the read's state, with the store naming what each card is
/// about, and the jobs in force once `job.list` has said which they are.
@MainActor public func activityBoardState(
    _ read: ReadState<ActivityBoardReturns>, store: Store, now: Date, zone: DrawingZone,
    jobsInForce: Set<JobId>? = nil
) -> ActivityBoardState {
    switch read {
    case .notAsked, .loading: return .loading
    case .failed: return .failed
    case .loaded(let board):
        let names = ActivityNames(store: store)
        let clock = ActivityClock(now: now, zone: zone)
        return .columns([
            ActivityColumn(kind: .upNext, cards: board.upNext.map { upNextCard($0, clock) }),
            ActivityColumn(
                kind: .running, cards: board.running.map { runningCard($0, names, clock) }),
            ActivityColumn(
                kind: .needsYou,
                cards: board.needsYou.map { needsYouCard($0, names, clock, jobsInForce) }),
            ActivityColumn(kind: .done, cards: board.done.map { doneCard($0, names, clock) }),
            ActivityColumn(kind: .didNotRun, cards: didNotRunCards(board.didNotRun, clock)),
        ])
    }
}

/// The board's records for a day the owner looks back on. Up next is about
/// now, whatever day was asked, so only today shows it.
public func activityLookingBack(_ read: ReadState<ActivityBoardReturns>)
    -> ReadState<ActivityBoardReturns>
{
    guard case .loaded(let board) = read else { return read }
    return .loaded(
        ActivityBoardReturns(
            upNext: [], running: board.running, needsYou: board.needsYou, done: board.done,
            didNotRun: board.didNotRun, atPos: board.atPos))
}

/// The board when the service offers no jobs. `activity.board` needs them,
/// so the page draws Needs you alone, from the attention records the watcher
/// keeps: the same entries the side menu and Home count for Activity, so a
/// press on that count lands on what it counted.
@MainActor public func activityBoardWithoutJobs(store: Store, now: Date, zone: DrawingZone)
    -> ActivityBoardState
{
    let names = ActivityNames(store: store)
    let clock = ActivityClock(now: now, zone: zone)
    let cards = activityNeedsYouWithoutJobs(store).needsYou.map {
        needsYouCard($0, names, clock, nil)
    }
    return .columns([ActivityColumn(kind: .needsYou, cards: cards)])
}

/// The board's records when the service offers no jobs: only Needs you,
/// questions first as the board puts them, and nothing else. A drawer opened
/// from it is drawn while its entry is still there.
@MainActor public func activityNeedsYouWithoutJobs(_ store: Store) -> ActivityBoardReturns {
    let entries = store.attention.filter { place(of: $0.kind) == .activity }
    let questions = entries.filter { $0.kind == .question }
    return ActivityBoardReturns(
        upNext: [], running: [], needsYou: questions + entries.filter { $0.kind != .question },
        done: [], didNotRun: [], atPos: store.appliedPlace ?? 0)
}

/// The owner's now and zone, which every card's times are said against.
struct ActivityClock {
    let now: Date
    let zone: DrawingZone

    func moment(_ time: Time) -> AppWords {
        activityMoment(time.date, now: now, in: zone)
    }
}

private func upNextCard(_ due: DueTime, _ clock: ActivityClock) -> ActivityBoardCard {
    let when = activityDue(due.at.date, now: clock.now, in: clock.zone)
    return ActivityBoardCard(
        id: "due \(due.job.job.rawValue) \(due.at.text)",
        title: .record(RecordText(due.job.job.rawValue)),
        line: .words(due.skipped ? when + ". " + ActivityWords.skippedByYou : when),
        mark: nil, flag: nil, foot: ActivityFoot(kind: .words(activityJobKind(due.job)), when: ""),
        opens: .dueTime(due), stops: nil)
}

@MainActor private func runningCard(
    _ working: Working, _ names: ActivityNames, _ clock: ActivityClock
) -> ActivityBoardCard {
    let minutes = activityMinutes(from: working.since.date, to: clock.now)
    return ActivityBoardCard(
        id: "running \(working.session.rawValue)",
        title: names.title(job: working.job?.job, session: working.session),
        line: .words("Step \(working.step)"), mark: .work, flag: nil,
        foot: ActivityFoot(
            kind: names.kind(job: working.job, session: working.session),
            when: "\(minutes) min"),
        opens: runningOpening(working, stop: names.stop(working.session)),
        stops: names.stop(working.session))
}

@MainActor private func needsYouCard(
    _ entry: AttentionEntry, _ names: ActivityNames, _ clock: ActivityClock,
    _ jobsInForce: Set<JobId>?
) -> ActivityBoardCard {
    let question = entry.question.flatMap { names.store.openQuestions[$0] }
    return ActivityBoardCard(
        id: "needs \(entry.id)",
        title: names.title(of: entry, question: question),
        line: question.map { .question($0.heading) } ?? .marked(entry.line),
        mark: needsYouMark(entry.kind), flag: nil,
        foot: ActivityFoot(
            kind: names.kind(of: entry, question: question),
            when: needsYouWhen(entry, question: question, clock)),
        opens: names.opening(of: entry, question: question, jobsInForce: jobsInForce),
        stops: nil)
}

/// A job's run at work opens its details in a drawer beside the board. A
/// chat's opens the chat, as does a run the store does not hold yet.
private func runningOpening(_ working: Working, stop: ActivityStop?) -> ActivityOpening {
    guard working.job != nil, let stop else { return .route(.chat(working.session)) }
    return .running(stop)
}

private func needsYouMark(_ kind: AttentionKind) -> ActivityMark {
    switch kind {
    case .failedRun: .fail
    case .uncheckedRun: .unknown
    default: .needs
    }
}

/// "by 14:38" for an open question, the run's time for a run, and "since"
/// for anything else that waits.
private func needsYouWhen(
    _ entry: AttentionEntry, question: Question?, _ clock: ActivityClock
) -> AppWords {
    if let question { return "by " + clock.moment(question.expiresAt) }
    switch entry.kind {
    case .failedRun, .uncheckedRun: return clock.moment(entry.since)
    default: return "since " + clock.moment(entry.since)
    }
}

@MainActor private func doneCard(
    _ run: Run, _ names: ActivityNames, _ clock: ActivityClock
) -> ActivityBoardCard {
    let (mark, words) = activityCheck(run)
    let ended = run.endedAt.map { clock.moment($0) } ?? ""
    return ActivityBoardCard(
        id: "done \(run.id.rawValue)",
        title: names.title(job: run.job?.job, session: run.session),
        line: .words(words), mark: mark,
        flag: run.seen ? nil : secondLookFlag(run.secondLook),
        foot: ActivityFoot(kind: names.kind(of: run), when: ended),
        opens: .route(run.job.map { .job($0.job) } ?? .chat(run.session)), stops: nil)
}

/// The flag of a pass worth a second look, with its first reason and how
/// many more there are.
private func secondLookFlag(_ looks: [SecondLook]) -> ActivityFlag? {
    guard let first = looks.first else { return nil }
    let more: AppWords = looks.count > 1 ? ", and \(looks.count - 1) more" : ""
    let why: [ActivityPiece] =
        switch ActivityWords.secondLookReason.shown(first.reason) {
        case .words(let words): [.words(words + more)]
        // A reason this app does not know is drawn as its own text.
        case .notKnown(let text): [.value(text)] + (looks.count > 1 ? [.words(more)] : [])
        }
    return ActivityFlag(words: ActivityWords.secondLook, why: why)
}

/// How a run's check went, as a dot and its words. Only a pass is ever said
/// as done: the board puts only passes under Done, and a card that is
/// anything else still says so.
public func activityCheck(_ run: Run) -> (ActivityMark, AppWords) {
    guard let verdict = run.verdict else { return (.work, ActivityWords.stillRunning) }
    switch (verdict.outcome, verdict.strength) {
    case (.pass, .verifies): return (.pass, ActivityWords.verified)
    case (.pass, _) where verdict.check == builtInCheck:
        // That check saw only that each change happened, so the card says
        // what the run did and nothing of a check.
        return (.light, whatItDid(run))
    case (.pass, _): return (.light, ResultWords.checkPassed)
    case (.fail, _): return (.fail, ActivityWords.failed)
    default:
        return (.unknown, run.seen ? ActivityWords.notCheckedSeen : ActivityWords.notChecked)
    }
}

private func whatItDid(_ run: Run) -> AppWords {
    if run.changes > 0 { return ActivityWords.changes(run.changes) }
    return run.job == nil ? ActivityWords.answered : ActivityWords.ran
}

/// One card for each run of times a job did not run in a row with the same
/// state and reason: "Skipped at 01:00 and 03:00. A later time ran in its
/// place."
private func didNotRunCards(_ missed: [Occurrence], _ clock: ActivityClock)
    -> [ActivityBoardCard]
{
    activityRuns(of: missed).map { group in
        let first = group[0]
        let times = group.map { clockTime($0.dueAt.date, in: clock.zone) }
        let state = ActivityWords.occurrenceState.shown(first.state)
        return ActivityBoardCard(
            id: "missed \(first.key.rawValue)",
            title: .record(RecordText(first.job.job.rawValue)),
            line: .said(activityMissedLine(state, at: times, reason: first.reason)),
            mark: .unknown, flag: nil,
            foot: ActivityFoot(kind: .words(activityJobKind(first.job)), when: ""),
            opens: .route(.activityMissed), stops: nil)
    }
}

/// The occurrences cut into runs of the same job, state and reason in a row.
func activityRuns(of occurrences: [Occurrence]) -> [[Occurrence]] {
    var groups: [[Occurrence]] = []
    for occurrence in occurrences {
        if let last = groups.last?.last, last.job == occurrence.job,
            last.state == occurrence.state, last.reason == occurrence.reason
        {
            groups[groups.count - 1].append(occurrence)
        } else {
            groups.append([occurrence])
        }
    }
    return groups
}

/// "Skipped at 01:00 and 03:00. A later time ran in its place." A state or a
/// reason this app does not know is drawn as its own text.
func activityMissedLine(_ state: ShownValue, at times: [AppWords], reason: String?)
    -> [ActivityPiece]
{
    let when: AppWords = times.isEmpty ? "." : " at " + activityList(times) + "."
    var pieces: [ActivityPiece]
    switch state {
    case .words(let words): pieces = [.words(words + when)]
    case .notKnown(let text): pieces = [.value(text), .words(when)]
    }
    guard let reason else { return pieces }
    guard let sentence = ActivityWords.occurrenceReason[reason] else {
        return pieces + [.words(" "), .value(RecordText(reason, look: .mono))]
    }
    // The words run on in one piece, so a known reason reads as one line.
    if case .words(let last) = pieces.last {
        return pieces.dropLast() + [.words(last + " " + sentence)]
    }
    return pieces + [.words(" " + sentence)]
}

/// "01:00", "01:00 and 03:00", "01:00, 03:00 and 05:00".
func activityList(_ items: [AppWords]) -> AppWords {
    guard items.count > 1 else { return items.first ?? "" }
    return AppWords.joined(Array(items.dropLast()), separator: ", ") + " and "
        + items[items.count - 1]
}

/// "Job", "Job, private", or "Rehearsal" for a rehearsal beside a job.
func activityJobKind(_ job: JobName) -> AppWords {
    if job.rehearsal { return ActivityWords.rehearsal }
    return job.private ? ActivityWords.privateJob : ActivityWords.job
}
