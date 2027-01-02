// The page of jobs: a card for each job with where it stands, the ones that
// need the owner first, then the ones with news. Under them are the jobs that
// are over, and each job the owner filled in and left before reading its check,
// which stays here, not saved, from the press that sent it.

import Foundation
import LinkRecords
import Words

/// The page's parts, or where its reads stand.
public enum JobsList: Sendable, Equatable {
    case loading
    case failed(ReadFailure)
    /// The page as it is.
    case loaded(JobsPage)
}

/// The parts of the page.
public struct JobsPage: Sendable, Equatable {
    /// The cards of the jobs that go on.
    public let cards: [JobsTile]
    /// The checks that go on. They have no card.
    public let checks: [CheckListRow]
    /// The jobs and checks that are over.
    public let finished: [JobsTile]
    /// What is not saved.
    public let drafts: [JobsDraftRow]

    /// Whether there is nothing on it.
    public var isEmpty: Bool {
        cards.isEmpty && checks.isEmpty && finished.isEmpty && drafts.isEmpty
    }
}

/// A job's card: its name, where it stands, and whether that wants the owner's
/// eye.
public struct JobsTile: Sendable, Equatable, Identifiable {
    /// The job.
    public let id: JobId
    /// What the card opens: its page, or for a check the chat it lives in.
    public let opens: Route
    /// Whether it is a check, which has no page.
    public let isCheck: Bool
    /// Its name.
    public let name: RecordText
    /// Where it stands, in a few words.
    public let headline: JobsLine
    /// The line under that, when there is more to say.
    public let line: JobsLine?
    /// Why the card comes before the others. None for one that can wait.
    public let mark: JobsTileMark?
    /// The page or sheet it keeps up to date, of which its card has a picture.
    public let keeps: ArtifactId?
}

/// What stands at the top of a card.
public enum JobsTileMark: Sendable, Equatable {
    /// The job can't go on, or something goes wrong, without the owner.
    case needsYou
    /// It has a result the owner has not opened.
    case new

    /// The mark's words.
    public var words: AppWords {
        switch self {
        case .needsYou: NeedsYouWords.needsYou
        case .new: JobsWords.new
        }
    }
}

/// A draft not saved yet, as the page shows it.
public struct JobsDraftRow: Sendable, Equatable {
    /// The draft's id, or that of the long work that makes it.
    public let draft: String
    /// The page it is saved on, which the row opens: the job's own for a
    /// change to one, else a new job's form.
    public let opens: Route
    /// The name the job would have.
    public let name: RecordText
    /// Why it is not in force.
    public let words: AppWords
    /// Whether the service holds it, so it can be deleted there. The form of
    /// one whose check is still being drafted is only in the app.
    public let isHeld: Bool

    /// Whether it changes a job rather than makes one.
    public var isChange: Bool {
        if case .jobEdit = opens { true } else { false }
    }
}

/// The page from `job.list`, what each job last came to, and what needs the
/// owner and is at work in the store, with the rows of the forms `left` while
/// their check is drafted. Nothing is listed until both are read, so a card
/// never moves under the pointer.
@MainActor public func jobsListState(
    list: ReadState<JobListReturns>, newest: ReadState<JobNewestReturns>,
    left: [JobsDraftRow], store: Store, now: Date, zone: DrawingZone
) -> JobsList {
    switch (list, newest) {
    case (.failed(let failure), _), (_, .failed(let failure)):
        return .failed(failure)
    case (.loaded(let answer), .loaded(let came)):
        let facts = JobsTileFacts(
            newest: jobsLastResults(came), stopped: jobsStopped(store, now: now),
            working: Set((store.status?.working ?? []).compactMap { $0.job?.job }),
            now: now, zone: zone)
        let shown = answer.jobs.map { (job: $0, tile: jobsTile($0, facts)) }
        let withCards = shown.filter { $0.job.watch == nil }
        let overChecks = shown.filter {
            $0.job.watch != nil && jobIsOver($0.job, now: now, zone: zone)
        }
        // One that is over and still has something to say waits among the rest.
        let isOver = { (job: Job, tile: JobsTile) in
            tile.mark == nil && !facts.working.contains(job.id)
                && jobIsOver(job, now: now, zone: zone)
        }
        let over = withCards.filter { isOver($0.job, $0.tile) } + overChecks
        return .loaded(
            JobsPage(
                cards: jobsInOrder(
                    withCards.filter { !isOver($0.job, $0.tile) }.map(\.tile), facts),
                checks: checkRows(
                    answer.jobs, asking: chatsAsking(store, now: now), now: now, zone: zone),
                finished: jobsInOrder(over.map(\.tile), facts),
                drafts: answer.drafts.compactMap { jobsDraftRow($0, jobs: answer.jobs) } + left))
    default:
        return .loading
    }
}

/// What the cards are made from.
struct JobsTileFacts {
    /// What each job last came to.
    let newest: [JobId: JobLastResult]
    /// The jobs that need the owner.
    let stopped: [JobId: JobsStop]
    /// The jobs with a run at work.
    let working: Set<JobId>
    let now: Date
    let zone: DrawingZone
}

private func jobsLastResults(_ came: JobNewestReturns) -> [JobId: JobLastResult] {
    let runs = Dictionary(came.runs.map { ($0.id, $0) }, uniquingKeysWith: { _, last in last })
    return Dictionary(
        came.occurrences.map { occurrence in
            (
                occurrence.job.job,
                JobLastResult(
                    occurrence: occurrence, run: occurrence.run.flatMap { runs[$0] })
            )
        }, uniquingKeysWith: { first, _ in first })
}

/// The chats that need the owner now, as the side menu lists them.
@MainActor private func chatsAsking(_ store: Store, now: Date) -> Set<SessionId> {
    Set(
        needsYouNow(store.attention, now: now).compactMap { entry in
            guard case .chat(let chat) = needsYouPlace(of: entry, in: store) else { return nil }
            return chat
        })
}

/// Why a job needs the owner.
struct JobsStop {
    /// The account that holds it up, in a line. Nil when it is the job's own
    /// question or result, which its page shows.
    let account: JobsLine?
}

/// The jobs that need the owner now: each that has a line in the side menu, and
/// each that an account holds up, whose line there is the account's.
@MainActor private func jobsStopped(_ store: Store, now: Date) -> [JobId: JobsStop] {
    var stopped: [JobId: JobsStop] = [:]
    for entry in needsYouNow(store.attention, now: now) {
        if case .job(let job) = needsYouPlace(of: entry, in: store), stopped[job] == nil {
            stopped[job] = JobsStop(account: nil)
        }
        for job in (entry.holdsUp ?? []).compactMap(\.job?.job) {
            stopped[job] = JobsStop(account: jobsHeldUp(by: entry))
        }
    }
    return stopped
}

/// What an account that needs the owner keeps a job from.
private func jobsHeldUp(by entry: AttentionEntry) -> JobsLine? {
    guard let name = entry.account ?? entry.connector.map(ToolNames.readable) else { return nil }
    let account = JobsLine([.record(RecordText(name))])
    return entry.kind == .signInEnding
        ? JobsLine("Waits for a new sign-in to ") + account
        : JobsLine("Waits until you look at ") + account
}

/// Those that need the owner, then those with news, then the rest. In each the
/// one with the newest result comes first, and one that has not run last.
private func jobsInOrder(_ tiles: [JobsTile], _ facts: JobsTileFacts) -> [JobsTile] {
    func rank(_ tile: JobsTile) -> Int {
        switch tile.mark {
        case .needsYou: 0
        case .new: 1
        case nil: 2
        }
    }
    func ran(_ tile: JobsTile) -> Date {
        facts.newest[tile.id]?.occurrence.dueAt.date ?? .distantPast
    }
    return tiles.sorted {
        (rank($0), ran($1), $0.id.rawValue) < (rank($1), ran($0), $1.id.rawValue)
    }
}

private func jobsTile(_ job: Job, _ facts: JobsTileFacts) -> JobsTile {
    let newest = facts.newest[job.id]
    let stands = jobStands(job, last: newest) ?? .notRunYet
    let mark: JobsTileMark? =
        facts.stopped[job.id] != nil
        ? .needsYou : newest?.isNews == true ? .new : nil
    return JobsTile(
        id: job.id, opens: checkHome(job).map { .chat($0) } ?? .job(job.id),
        isCheck: job.watch != nil, name: jobsName(job), headline: stands.headline,
        line: jobsTileLine(job, stands: stands, facts), mark: mark, keeps: job.keeps)
}

/// The line under the headline: what is so now comes before what the job said
/// when it last ran, and what is next only stands in for that.
private func jobsTileLine(_ job: Job, stands: JobStands, _ facts: JobsTileFacts) -> JobsLine? {
    if facts.working.contains(job.id) { return JobsLine("Running now") }
    if jobIsOver(job, now: facts.now, zone: facts.zone) { return stands.line }
    if !job.enabled { return JobsLine(jobPaused(job, now: facts.now, zone: facts.zone)) }
    if let account = facts.stopped[job.id]?.account { return account }
    return stands.line ?? jobNextRun(job, now: facts.now, zone: facts.zone)
}

/// Why a new job's draft waits.
private func jobsDraftWords(_ draft: JobDraft) -> AppWords {
    if draft.hasNoCheckOfItsOwn { return "Not saved" }
    return draft.checkText == nil
        ? "Not saved: its check is being drafted" : "Not saved: check not read yet"
}

/// The row of a draft, or nil for a change that can't be saved any more.
private func jobsDraftRow(_ draft: JobDraft, jobs: [Job]) -> JobsDraftRow? {
    let name = jobsName(draft.job)
    if draft.replaces != nil {
        guard jobsCanSaveChange(draft, to: jobs) else { return nil }
        return JobsDraftRow(
            draft: draft.draft, opens: .jobEdit(draft.job.id), name: name,
            words: "A change that isn't saved", isHeld: true)
    }
    return JobsDraftRow(
        draft: draft.draft, opens: .jobForm(draft: draft.draft), name: name,
        words: jobsDraftWords(draft),
        isHeld: true)
}
