// "Pause everything": what its switch shows, from the status, and the two acts
// it sends. Each is one press, since neither gives any work more than it had.

import Foundation
import LinkRecords
import Observation
import Words

/// The switch, on the status page and in the menu bar's panel.
public struct PauseShown: Sendable, Equatable {
    /// Whether everything is paused, as the status says.
    public let on: Bool
    /// The line under it: since when, or what it would do.
    public let line: AppWords
    /// Whether it may be pressed now, and whether it is drawn at all: a
    /// service that can't pause has no switch.
    public let press: MaySend
}

/// The switch for a source in this state, with times said from now in the
/// owner's zone.
public func pauseShown(
    _ state: WatcherState, status: Status?, facts: LinkFacts?, now: Date, zone: DrawingZone
) -> PauseShown {
    let since = status?.pausedSince
    return PauseShown(
        on: since != nil,
        line: since.map { "Paused since " + StatusTimes.short($0.date, now: now, zone: zone) }
            ?? PauseWords.offLine,
        press: state.maySend(
            (since == nil ? Calls.workPause.row : Calls.workResume.row), offered: facts))
}

/// The switch's two acts.
@MainActor @Observable public final class PauseSwitch {
    /// Pauses everything. None on a source that takes no act.
    public let pause: ActControl<WorkPauseParams, WorkPauseReturns>?
    /// Lets it go on.
    public let resume: ActControl<WorkResumeParams, WorkResumeReturns>?

    /// The switch of the source whose act runner this is.
    public init(acts: ActRunner?) {
        pause = acts?.control(for: Calls.workPause)
        resume = acts?.control(for: Calls.workResume)
    }

    /// Whether neither act is on its way, so a press is taken.
    public var takesPress: Bool {
        guard let pause, let resume else { return false }
        return pause.state.isAtAnEnd && resume.state.isAtAnEnd
    }

    /// The owner flipped the switch.
    public func flipped(to on: Bool) async {
        if on {
            await pause?.press(WorkPauseParams())
        } else {
            await resume?.press(WorkResumeParams())
        }
    }
}

/// The switch's words.
public enum PauseWords {
    /// Its name.
    public static let title: AppWords = "Pause everything"
    /// Under it while nothing is paused, since its name alone doesn't say
    /// that a chat still answers.
    public static let offLine: AppWords = "Jobs and other background work stop. Chats still work."
}
