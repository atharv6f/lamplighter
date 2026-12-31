// The checks at the foot of the page of jobs, a row for each: its name and the
// newest it said. A check has no page, so a row opens the chat it lives in.

import Foundation
import LinkRecords
import Words

/// A check's row in the list.
public struct CheckListRow: Sendable, Equatable, Identifiable {
    /// The check.
    public let id: JobId
    /// The chat it lives in, which the row opens.
    public let chat: SessionId
    /// What it looks at, for the row's mark.
    public let kind: WatchKind
    /// Its name.
    public let name: RecordText
    /// What it last found, or how it stands.
    public let line: JobsLine
    /// Whether its chat needs the owner.
    public let needsYou: Bool
    /// Whether it looks, for what the row's menu offers.
    public let power: CheckPower
}

/// The rows of the checks that haven't ended, those that need the owner first and
/// then as the service lists them. `asking` is the chats that need the owner now.
func checkRows(
    _ jobs: [Job], asking: Set<SessionId>, now: Date, zone: DrawingZone
) -> [CheckListRow] {
    let rows = jobs.compactMap { checkRow($0, asking: asking, now: now, zone: zone) }
        .filter { $0.power != .ended }
    return rows.filter(\.needsYou) + rows.filter { !$0.needsYou }
}

/// The chat a check lives in. Nil for a job that is none.
func checkHome(_ job: Job) -> SessionId? { job.watch == nil ? nil : job.fromChat }

/// The row of a check. Nil for a job that is none.
func checkRow(
    _ job: Job, asking: Set<SessionId>, now: Date, zone: DrawingZone
) -> CheckListRow? {
    guard let watch = job.watch, let chat = checkHome(job) else { return nil }
    let power = checkPower(job, now: now, zone: zone)
    // Only the newest: what was found before it may be answered long since.
    let needsYou = asking.contains(chat)
    let must = needsYou ? watch.found.first.flatMap { $0.needsOwner ? $0 : nil } : nil
    return CheckListRow(
        id: job.id, chat: chat, kind: watch.kind, name: jobsName(job),
        line: checkLine(job, watch: watch, must: must, power: power),
        needsYou: needsYou, power: power)
}

private func checkLine(
    _ job: Job, watch: JobWatch, must: WatchFinding?, power: CheckPower
) -> JobsLine {
    if let must { return recorded(must.headline) }
    if case .paused(let words) = power { return JobsLine(words) }
    // A look that found nothing says how things are now, so it is newer than what
    // was found before it.
    if let newest = job.standing?.headline { return recorded(newest) }
    return watch.found.first.map { recorded($0.headline) } ?? JobsLine(CheckWords.nothingYet)
}

private func recorded(_ text: MarkedText) -> JobsLine {
    JobsLine([.record(RecordText(text.text))])
}

/// That the checks in these chats stop when the chats are deleted. Nil when none
/// is there, or the jobs aren't read yet. One that has ended is over already.
public func checksStop(
    with chats: [SessionId], in list: ReadState<JobListReturns>, now: Date, zone: DrawingZone
) -> AppWords? {
    guard case .loaded(let answer) = list else { return nil }
    let count = answer.jobs.count { job in
        checkHome(job).map(chats.contains) == true && !jobIsOver(job, now: now, zone: zone)
    }
    return count == 0 ? nil : CheckWords.stop(count, with: chats.count)
}
