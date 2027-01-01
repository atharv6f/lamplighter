// Laying out a job's page. A move is drawn at once and sent, and the page says
// what was done with an Undo. What the service turned down goes back to where it
// was, with the reason. The next move waits for the page's new read, whose mark
// it carries.

import LinkRecords
import Observation
import Words

/// What the owner did last with the page, as it is said with its Undo.
public struct JobArranged: Sendable, Equatable {
    /// What was done: "Coming up moved".
    public let said: JobsLine
    /// The layout before. Nil for the one a job starts with.
    public let before: JobLayout?
}

/// The page as the owner sees it when they change it.
public struct JobPageDrawn: Sendable, Equatable {
    /// Where its parts stand.
    public let layout: JobLayout
    /// The layout its read gave. Nil while the owner has made none.
    public let saved: JobLayout?
    /// The mark of the job in that read.
    public let jobHash: Hash

    /// The page with this layout, over what its read gave.
    public init(layout: JobLayout, saved: JobLayout?, jobHash: Hash) {
        self.layout = layout
        self.saved = saved
        self.jobHash = jobHash
    }
}

/// The layout of one job's page while the owner changes it.
@MainActor @Observable public final class JobArranging {
    /// Saves a layout. None on the reader, which takes no act.
    public let saving: ActControl<JobArrangeParams, JobArrangeReturns>?
    /// What was done last, until the next change or until it was read.
    public private(set) var done: JobArranged?
    /// The layout sent, drawn until the page's own read shows it.
    private var sent: Sent?
    @ObservationIgnored private let job: JobId

    private struct Sent: Equatable { let layout: JobLayout? }

    /// The act of the job, through the source's act runner.
    public init(job: JobId, acts: ActRunner?) {
        self.job = job
        saving = acts?.control(for: Calls.jobArrange)
    }

    /// Whether a move would be sent: none is on its way or not yet read back.
    public var mayChange: Bool { saving?.state.isAtAnEnd == true && sent == nil }

    /// The layout to draw over what was read.
    public func drawn(over read: JobLayout?) -> JobLayout? { sent.map(\.layout) ?? read }

    /// The owner changed the page as it was `drawn` to this layout. `said` is what
    /// the page then says of it.
    public func change(
        from drawn: JobPageDrawn, to layout: JobLayout, saying said: JobsLine
    ) async {
        guard mayChange, layout != drawn.layout else { return }
        done = nil
        guard await save(layout, shown: drawn.jobHash) else { return }
        done = JobArranged(said: said, before: drawn.saved)
    }

    /// "Undo": the layout before the last change.
    public func undo(shown: Hash) async {
        guard mayChange, let last = done else { return }
        done = nil
        _ = await save(last.before, shown: shown)
    }

    /// The line was there long enough to be read.
    public func doneWasRead() { done = nil }

    /// The page's read shows another job by now.
    public func jobChanged() { sent = nil }

    /// The owner left the page. Nothing more is sent by itself.
    public func leave() { saving?.leave() }

    private func save(_ layout: JobLayout?, shown: Hash) async -> Bool {
        sent = Sent(layout: layout)
        await saving?.press(JobArrangeParams(job: job, jobHash: shown, layout: layout))
        guard saving?.state == .done else {
            sent = nil
            return false
        }
        return true
    }
}

/// What the page says was done with a part.
public enum JobArrangedWords {
    /// "Coming up moved".
    public static func moved(_ name: JobsLine) -> JobsLine { name + " moved" }
    /// "Coming up is off the page".
    public static func off(_ name: JobsLine) -> JobsLine { name + " is off the page" }
    /// "Coming up is back".
    public static func back(_ name: JobsLine) -> JobsLine { name + " is back" }
    /// "Renamed", once the page already shows the new name.
    public static let renamed = JobsLine("Renamed")
    /// The entry of the page's menu for a part that is off it: "Show Coming up".
    public static func show(_ name: JobsLine) -> JobsLine { JobsLine("Show ") + name }
    /// Takes the last change of the page back.
    public static let undo: AppWords = "Undo"
}
