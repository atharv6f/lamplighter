// The status page: how the service is and since when, each program it needs
// and whether it answers, the heartbeat, the day's use against its limits, and
// the latest notices. "Status" and "StatusLocal" are this page; the second is
// the page while only the model on this Mac does the work, where no money is
// spent and nothing is said to be missing.

import Foundation
import LinkRecords
import Words

/// What the status page draws.
public struct StatusState: Sendable, Equatable {
    /// "Lamplighter is running", by the status's state.
    public let heading: AppWords
    /// "Since 1:21 PM today."
    public let since: AppWords
    /// The programs the service watches, in the service's order.
    public let programs: [StatusProgram]
    /// The heartbeat's row.
    public let heartbeat: StatusHeartbeat
    /// The day's use against the limits.
    public let today: StatusToday
    /// The latest three notices, newest first. Nil when the service lists
    /// no `notices`, so the part is left out.
    public let notices: [SavedNoticeRow]?
    /// The keep-here switch, as the status says it is.
    public let keepHere: KeepHereCard
    /// Where the service writes its log, as it says it. Nil from a service
    /// that does not say, so the row is left out.
    public let log: RecordText?
}

/// The keep-here switch on the status page, a row that opens its page.
public struct KeepHereCard: Sendable, Equatable {
    /// Whether it is on.
    public let on: Bool
    /// The line under it.
    public let line: AppWords
}

/// A program the service watches.
public struct StatusProgram: Sendable, Equatable {
    /// Its name: the canvas's words for one the app knows, or the service's
    /// own name for one it does not.
    public let name: ShownValue
    /// The line under the name.
    public let detail: StatusProgramDetail?
    /// Whether it answers now.
    public let answering: Bool
    /// "Answering", or "Not answering since 1:52 PM".
    public let state: AppWords
}

/// The line under a program's name.
public enum StatusProgramDetail: Sendable, Equatable {
    /// The app's own words.
    case words(AppWords)
    /// The model's name, and whether all work runs on it.
    case model(RecordText, allWorkRunsOnIt: Bool)
}

/// The heartbeat's row: the line under its name and its state at the right.
public struct StatusHeartbeat: Sendable, Equatable {
    /// What it is, or that it is not set up.
    public let detail: AppWords
    /// "Last ping at 2:15 PM", "No ping yet" or "Off".
    public let state: AppWords
}

/// The day's use, on a row that opens the usage settings.
public struct StatusToday: Sendable, Equatable {
    /// "Today: $0.40 of $3.00, and 14 of 100 runs".
    public let line: AppWords
    /// The line under it: that no money is spent, or how many calls had no
    /// price and are in no sum.
    public let detail: AppWords?
}

/// What the status page reads besides the store's status: whether the
/// service lists notices, the models on this Mac, and whether only the model
/// on this Mac does the work.
public struct StatusReads: Sendable, Equatable {
    /// Whether the service lists `notices`.
    public let listsNotices: Bool
    /// The models that run on this Mac, from `model.list`. Empty until that
    /// read is in.
    public let modelsOnThisMac: [Model]
    /// Whether only the model on this Mac does the work.
    public let onlyThisMac: Bool

    /// The reads.
    public init(listsNotices: Bool, modelsOnThisMac: [Model], onlyThisMac: Bool) {
        self.listsNotices = listsNotices
        self.modelsOnThisMac = modelsOnThisMac
        self.onlyThisMac = onlyThisMac
    }
}

extension StatusReads {
    /// The reads as a source holds them now.
    @MainActor public init(of source: Source) {
        var models: [Model] = []
        if case .loaded(let answer) = source.loader.state(Calls.modelList, ModelListParams()) {
            models = answer.models.filter(\.onThisMac)
        }
        self.init(
            listsNotices: source.store.facts?.offers(Calls.noticeList.row.capability) == true,
            modelsOnThisMac: models, onlyThisMac: source.loader.onlyThisMac)
    }
}

extension StatusReads {
    /// The one model the service watches, which it names only when there are
    /// more. It says of the others on this Mac nothing on whether they answer.
    fileprivate var watched: Model? {
        modelsOnThisMac.first { $0.up != nil }
    }

    /// The name a model is shown by on every page, from its name in the
    /// settings, which is all the service's status gives.
    fileprivate func shownName(of model: String) -> RecordText {
        RecordText(modelsOnThisMac.first { $0.name == model }?.shownName ?? model)
    }
}

/// How many notices the status page lists.
private let latestNoticeCount = 3

/// The status page, from the service's status, the store's notices and the
/// reads, with times said from now in the owner's zone.
public func statusState(
    _ status: Status, notices: [Notice], reads: StatusReads, now: Date, zone: DrawingZone
) -> StatusState {
    StatusState(
        heading: StatusWords.heading(status.state),
        since: StatusTimes.since(status.upSince.date, now: now, zone: zone),
        programs: status.programs.map { program($0, reads: reads, now: now, zone: zone) },
        heartbeat: heartbeat(status.heartbeat, now: now, zone: zone),
        today: today(status.today, onlyThisMac: reads.onlyThisMac),
        notices: reads.listsNotices
            ? notices.prefix(latestNoticeCount).map { SavedNoticeRow($0, now: now, zone: zone) }
            : nil,
        keepHere: KeepHereCard(
            on: status.keepHere,
            line: status.keepHere ? KeepHereWords.onCardLine : KeepHereWords.offLine),
        log: status.log.map { RecordText($0) })
}

/// A program's row. The service names its local model "Local model", or
/// "Local model" and the model's name when it has more than one.
private func program(_ program: Program, reads: StatusReads, now: Date, zone: DrawingZone)
    -> StatusProgram
{
    // A program down since another day says the day, so "since 1:52 PM" never
    // reads as today when it was yesterday.
    let state =
        program.downSince.map {
            StatusWords.notAnswering(since: StatusTimes.short($0.date, now: now, zone: zone))
        } ?? StatusWords.answering
    let localPrefix = "Local model "
    if program.name.hasPrefix(localPrefix) {
        let model = String(program.name.dropFirst(localPrefix.count))
        return StatusProgram(
            name: .words("The model on this Mac"),
            detail: .model(reads.shownName(of: model), allWorkRunsOnIt: reads.onlyThisMac),
            answering: program.downSince == nil, state: state)
    }
    guard let known = StatusWords.programs[program.name] else {
        return StatusProgram(
            name: .notKnown(RecordText(program.name)), detail: nil,
            answering: program.downSince == nil, state: state)
    }
    let detail: StatusProgramDetail? =
        if let words = known.detail {
            .words(words)
        } else if program.name == "Local model", let model = reads.watched {
            .model(reads.shownName(of: model.name), allWorkRunsOnIt: reads.onlyThisMac)
        } else {
            nil
        }
    return StatusProgram(
        name: .words(known.name), detail: detail, answering: program.downSince == nil,
        state: state)
}

private func heartbeat(_ facts: HeartbeatFacts, now: Date, zone: DrawingZone) -> StatusHeartbeat {
    guard facts.setUp else {
        return StatusHeartbeat(
            detail: StatusWords.heartbeatOff, state: StatusWords.heartbeatOffState)
    }
    let state =
        facts.lastPing.map {
            "Last ping " + StatusTimes.at($0.date, now: now, zone: zone)
        } ?? StatusWords.noPingYet
    return StatusHeartbeat(detail: StatusWords.heartbeatOn, state: state)
}

/// "Today: $0.40 of $3.00, and 14 of 100 runs", or "Today: $0.40, and 14 runs"
/// where no limit is set. With only the model on this
/// Mac there is no spend to show, since that model has no price, which is
/// not $0.00. Calls with no price are in no sum, so the line under says how
/// many there were rather than counting them as free.
private func today(_ day: DayUse, onlyThisMac: Bool) -> StatusToday {
    let runs: AppWords =
        if let most = day.capRuns {
            "\(countWords(day.runs)) of \(countWords(most)) runs"
        } else {
            day.runs == 1 ? "1 run" : "\(countWords(day.runs)) runs"
        }
    if onlyThisMac {
        return StatusToday(line: "Today: " + runs, detail: StatusWords.noMoneySpent)
    }
    let unpriced: AppWords? =
        switch day.unpricedCalls {
        case ...0: nil
        case 1: "1 call had no price, so it is in no sum."
        default: "\(countWords(day.unpricedCalls)) calls had no price, so they are in no sum."
        }
    let spent = moneyWords(day.spent) + (day.cap.map { " of " + moneyWords($0) } ?? "")
    return StatusToday(line: "Today: " + spent + ", and " + runs, detail: unpriced)
}
