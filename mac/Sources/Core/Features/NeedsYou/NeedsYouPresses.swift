// What the owner presses about a thing that needs them, beside its answer:
// "Later", "Bring it back", "Done", and "Run it again" on a chat's failed run.

import Foundation
import LinkRecords
import Observation
import Words

/// The presses of one page, kept while the page is open.
@MainActor @Observable public final class NeedsYouPresses {
    /// Puts a thing off. This act and the others are nil on a source that
    /// takes no act.
    public let later: ActControl<AttentionPutOffParams, AttentionPutOffReturns>?
    /// Brings a thing that was put off back now.
    public let bringBack: ActControl<AttentionBringBackParams, AttentionBringBackReturns>?
    /// Says that the owner has seen to what a run left.
    public let done: ActControl<RunMarkSeenParams, RunMarkSeenReturns>?
    /// Starts a failed run again.
    public let again: ActControl<RunAgainParams, RunAgainReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        later = acts?.control(for: Calls.attentionPutOff)
        bringBack = acts?.control(for: Calls.attentionBringBack)
        done = acts?.control(for: Calls.runMarkSeen)
        again = acts?.control(for: Calls.runAgain)
    }

    /// The owner pressed "Later": it is back at nine the next morning.
    public func putOff(_ entry: AttentionEntry, now: Date, zone: DrawingZone) async {
        await later?.press(
            AttentionPutOffParams(entry: entry.id, until: needsYouLater(now: now, zone: zone)))
    }

    /// The owner pressed "Undo" on a reminder.
    public func bringBack(_ entry: AttentionEntry) async {
        await bringBack?.press(AttentionBringBackParams(entry: entry.id))
    }

    /// The owner pressed "Done" on what a run left.
    public func markDone(_ run: RunId) async {
        await done?.press(RunMarkSeenParams(runs: [run]))
    }

    /// The owner pressed "Run it again".
    public func runAgain(_ run: RunId) async {
        await again?.press(RunAgainParams(run: run))
    }

    /// The owner left the page.
    public func leave() {
        later?.leave()
        bringBack?.leave()
        done?.leave()
        again?.leave()
    }
}
