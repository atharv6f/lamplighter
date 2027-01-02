// How a job works, on a page of its own: what it does, what it was told since,
// what it reads, what it sends, and when and on which model it runs. What it
// was told since can be taken back there, one line at a time.

import LinkRecords
import Observation
import Words

/// What the page "How it works" draws.
public struct JobHow: Sendable, Equatable {
    /// The job's name.
    public let name: RecordText
    /// What it was set up to do.
    public let does: MarkedText
    /// What the owner told it since, oldest first.
    public let toldSince: [JobToldSince]
    /// What it reads.
    public let reads: [JobHowRow]
    /// Where it sends, and what it asks first. Empty for a job that only writes to
    /// the owner.
    public let sends: [JobHowRow]
    /// When it runs, and on what.
    public let runs: [JobHowRow]
    /// The mark of the job as shown.
    public let jobHash: Hash
}

/// One line the owner told a job after it was set up.
public struct JobToldSince: Sendable, Equatable, Identifiable {
    /// Its place among the job's lines, which the act names it by.
    public let id: Int
    /// The words.
    public let text: MarkedText
}

/// One row: what, and how.
public struct JobHowRow: Sendable, Equatable {
    /// What it is: "Gmail", or "Model".
    public let title: JobsLine
    /// How: "Asks first". Nil when the title says it all.
    public let detail: JobsLine?
    /// The page a press opens, to see more or to change it.
    public let opens: Route?
}

/// The page, from the job's read.
public func jobHow(
    _ job: Job, accounts: [Connector], models: [Model], zone: DrawingZone
) -> JobHow {
    let told = job.told ?? []
    return JobHow(
        name: jobsName(job), does: told.first?.text ?? job.brief,
        toldSince: told.enumerated().dropFirst().map { JobToldSince(id: $0, text: $1.text) },
        reads: jobReadsRows(job, accounts), sends: jobSendsRows(job, accounts),
        runs: [
            JobHowRow(
                title: JobsLine(JobHowWords.when),
                detail: jobsSchedule(job, accounts: accounts, ownerZone: zone),
                opens: .jobEdit(job.id)),
            JobHowRow(
                title: JobsLine(JobHowWords.model), detail: jobsCardModel(job, among: models),
                opens: .jobEdit(job.id)),
        ],
        jobHash: job.jobHash)
}

private func jobReadsRows(_ job: Job, _ accounts: [Connector]) -> [JobHowRow] {
    let connected = jobServers(job).map { server in
        JobHowRow(
            title: JobsLine([.record(RecordText(jobAccountName(server, among: accounts)))]),
            detail: nil,
            opens: accounts.contains { $0.server == server } ? .connector(server: server) : nil)
    }
    let repo = job.repo.map {
        [
            JobHowRow(
                title: JobsLine([.record(RecordText($0))]), detail: JobsLine(JobHowWords.copy),
                opens: nil)
        ]
    }
    return connected + (repo ?? [])
        + [JobHowWords.files, JobHowWords.web].map {
            JobHowRow(title: JobsLine($0), detail: nil, opens: nil)
        }
}

/// Each place it sends to by itself, then what it asks before doing. A job that can
/// send nowhere has no row.
private func jobSendsRows(_ job: Job, _ accounts: [Connector]) -> [JobHowRow] {
    let byItself = (job.sends ?? []).map { place in
        JobHowRow(
            title: JobsLine([.record(RecordText(place.name))]),
            detail: JobsLine(JobHowWords.byItself), opens: nil)
    }
    let asks: AppWords? =
        job.repo != nil
        ? JobHowWords.pushes
        : jobOnlyWritesToYou(job)
            ? nil : byItself.isEmpty ? JobHowWords.anything : JobHowWords.anythingElse
    return byItself
        + (asks.map {
            [
                JobHowRow(
                    title: JobsLine($0), detail: JobsLine(JobHowWords.asksFirst), opens: nil)
            ]
        } ?? [])
}

/// Taking back what a job was told since, with its Undo.
@MainActor @Observable public final class JobUntelling {
    /// Takes a line back. None on the reader, which takes no act.
    public let taking: ActControl<JobUntellParams, JobUntellReturns>?
    /// Tells it again, which puts the job back as it was before its last change.
    public let telling: ActControl<JobPutBackParams, JobPutBackReturns>?
    private var removed: Removed?
    @ObservationIgnored private let job: JobId

    /// A line that was taken back: the job's mark before, and after once its read
    /// shows it.
    private struct Removed {
        let before: Hash
        var after: Hash?
        var isSaved = false
    }

    /// The acts of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        taking = acts?.control(for: Calls.jobUntell)
        telling = acts?.control(for: Calls.jobPutBack)
    }

    /// Whether a press on a line would take it back.
    public var mayTake: Bool {
        taking?.state.isAtAnEnd == true && telling?.state.isAtAnEnd == true
    }

    /// Whether "Removed" is said, with its Undo. Only while nothing else changed the
    /// job since, or Undo would take that back.
    public var mayUndo: Bool { removed?.isSaved == true && removed?.after != nil && mayTake }

    /// The owner took the line back.
    public func take(_ line: JobToldSince, shown: Hash) async {
        guard mayTake else { return }
        removed = Removed(before: shown)
        await taking?.press(JobUntellParams(job: job, jobHash: shown, line: line.id))
        if taking?.state == .done { removed?.isSaved = true } else { removed = nil }
    }

    /// "Undo". The owner read the line as they took it back, so the press is their
    /// yes to it. Where the service asks for more than a press, its card asks.
    public func undo() async {
        guard mayUndo, let shown = removed?.after else { return }
        removed = nil
        await telling?.press(JobPutBackParams(job: job, jobHash: shown))
        await telling?.confirm()
    }

    /// The page's read shows the job with this mark.
    public func jobIs(_ mark: Hash) {
        guard let removed, mark != removed.before else { return }
        if removed.after == nil {
            self.removed?.after = mark
        } else if removed.after != mark {
            self.removed = nil
        }
    }

    /// "Removed" was there long enough to be read.
    public func removedWasRead() { removed = nil }

    /// The owner left the page. Nothing more is sent by itself.
    public func leave() {
        taking?.leave()
        telling?.leave()
    }
}

/// The words of the page.
public enum JobHowWords {
    /// Its title, and the entry that opens it.
    public static let title: AppWords = "How it works"
    /// Over what it was set up to do.
    public static let does: AppWords = "What it does"
    /// Over what it was told since.
    public static let told: AppWords = "What you've told it since"
    /// In the place of those with none.
    public static let nothingYet: AppWords = "Nothing yet"
    /// Takes a line back, for VoiceOver.
    public static let remove: AppWords = "Remove"
    /// After a line was taken back.
    public static let removed = JobsLine("Removed")
    /// Over what it reads.
    public static let reads: AppWords = "What it reads"
    /// Over where it sends.
    public static let sends: AppWords = "What it sends"
    /// For a job that sends nothing.
    public static let onlyToYou: AppWords = "Nothing. It only writes to you."
    /// Over when it runs and on what.
    public static let runs: AppWords = "How it runs"
    static let when: AppWords = "Runs"
    static let model: AppWords = "Model"
    static let copy: AppWords = "Works in a copy"
    static let files: AppWords = "Files on this Mac"
    static let web: AppWords = "The web"
    static let byItself: AppWords = "By itself"
    static let asksFirst: AppWords = "Asks first"
    static let pushes: AppWords = "Pushes"
    static let anything: AppWords = "Anything"
    static let anythingElse: AppWords = "Anything else"
}
