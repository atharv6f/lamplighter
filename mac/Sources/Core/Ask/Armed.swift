// The rule that keeps a press from landing by accident: a card's controls,
// and a control in a row that sends an act, take a press only once a second
// has passed since the card or row last appeared, moved or changed, and
// only while its window is in front.

import Observation
import Ports

/// Whether a card, or a control in a row, takes a press now.
///
/// The view reports the events; the count is kept here on the injected
/// clock, so a test moves the time by hand. Each event starts the second
/// again from zero, and a press before it has passed does nothing. While
/// the window is behind another, nothing counts: the card is drawn off, so
/// the click that brings the window forward is not mistaken for a press
/// that was taken.
@MainActor @Observable public final class Armed {
    /// Whether a press is taken now.
    public private(set) var isArmed = false

    @ObservationIgnored private let clock: any Clock
    @ObservationIgnored private var counting: Task<Void, Never>?
    /// A view that never says where its window is counts as in front.
    @ObservationIgnored private var windowInFront = true

    /// Makes the rule for one card or row, not armed until it appears.
    public init(clock: any Clock) {
        self.clock = clock
    }

    /// The card or row appeared.
    public func appeared() {
        startAgain()
    }

    /// The app's window became the front window. The click that brought it
    /// there lands on a card that is not armed.
    public func windowCameToFront() {
        windowInFront = true
        startAgain()
    }

    /// The app's window went behind another, or the app left the front.
    /// The card is off until the window comes back and a second passes.
    public func windowWentBehind() {
        windowInFront = false
        stop()
    }

    /// The card's or row's frame moved or changed size.
    public func moved() {
        startAgain()
    }

    /// The question, challenge or record under it changed.
    public func recordChanged() {
        startAgain()
    }

    /// The owner pressed on it before it takes a press, as in a row of quick clicks
    /// that began elsewhere. The next of them must not land either.
    public func pressedEarly() {
        if !isArmed { startAgain() }
    }

    /// The card or row is gone. Nothing counts until it appears again.
    public func gone() {
        stop()
    }

    private func stop() {
        counting?.cancel()
        counting = nil
        isArmed = false
    }

    private func startAgain() {
        stop()
        guard windowInFront else { return }
        counting = Task { [weak self, clock] in
            guard await clock.wait(seconds: Limits.armedAfterSeconds), !Task.isCancelled else {
                return
            }
            self?.isArmed = true
        }
    }
}
