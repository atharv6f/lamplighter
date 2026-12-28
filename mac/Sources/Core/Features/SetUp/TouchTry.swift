// The step where the owner tries what they will be asked for before anything is
// sent: a finger on the Touch ID key, or the Mac's password. Nothing is sent or
// signed here; it is only a try.

import Observation
import Ports
import Words

/// The try and what became of it.
@MainActor @Observable public final class TouchTry {
    /// Where the try is.
    public enum Stage: Sendable, Equatable {
        /// It waits for a finger.
        case finger
        /// This Mac has no Touch ID to use now, so only its password is asked.
        case passwordOnly
        /// This Mac can ask for neither.
        case cannotAsk
        /// It worked.
        case worked
    }

    /// Where the try is.
    public private(set) var stage: Stage
    /// Whether macOS's own box asks for the password now.
    public private(set) var asksPassword = false

    @ObservationIgnored private let finger: any FingerWait
    @ObservationIgnored private let presence: any PresenceCheck
    @ObservationIgnored private let clock: any Clock

    /// A try with the Mac's own ways to ask.
    public init(
        finger: any FingerWait, presence: any PresenceCheck, clock: any Clock,
        stage: Stage = .finger
    ) {
        self.finger = finger
        self.presence = presence
        self.clock = clock
        self.stage = stage
    }

    /// The step opened again: an earlier try counts for nothing.
    public func startAgain() {
        stage = .finger
    }

    /// Waits for a finger until one worked, this Mac turns out to have no
    /// Touch ID, or the task is cancelled. macOS ends a wait when the window
    /// leaves the front, so an ended one is begun again a moment later.
    public func waitForFinger() async {
        while !Task.isCancelled, stage == .finger {
            guard await finger.canWait() else {
                if stage == .finger { stage = .passwordOnly }
                return
            }
            if !asksPassword {
                let answer = await finger.waitForOwner(reason: SetUpWords.touchReason.text)
                guard !Task.isCancelled else { return }
                if answer == .confirmedByTouchID {
                    stage = .worked
                    return
                }
            }
            guard await clock.wait(seconds: 1) else { return }
        }
    }

    /// "Use my password": macOS's own box asks for it.
    public func usePassword() async {
        guard !asksPassword, stage != .worked else { return }
        asksPassword = true
        defer { asksPassword = false }
        switch await presence.askForPassword(reason: SetUpWords.touchReason.text) {
        case .confirmedByPassword, .confirmedByTouchID: stage = .worked
        case .notPossible: stage = .cannotAsk
        case .cancelled: break
        }
    }
}

extension TouchTry {
    /// A try that asks this Mac for nothing, for the trial app and a picture,
    /// which may not.
    public static func asksNothing(_ stage: Stage) -> TouchTry {
        TouchTry(
            finger: NoProofs(), presence: NoProofs(), clock: StandingClock(time: .distantPast),
            stage: stage)
    }
}
