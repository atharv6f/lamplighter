// Whether a control that sends an act may be pressed now, read from the
// main source's state. With no link nothing is sent, so every such control
// is disabled and says why, or is left out.

import LinkRecords

/// What a control that sends an act does in the state the app is in.
public enum MaySend: Sendable, Equatable {
    /// It is enabled.
    case yes
    /// It is enabled, and what it sends is kept until safe mode ends.
    case kept
    /// It is disabled, with the words of this state.
    case disabled(WatcherState)
    /// It is not drawn.
    case leftOut

    /// Whether the act may be sent.
    public var sends: Bool {
        self == .yes || self == .kept
    }
}

extension WatcherState {
    /// What a control that sends the act does in this state, given what the
    /// last hello said the service offers.
    public func maySend(_ act: CallRow, offered facts: LinkFacts?) -> MaySend {
        // A capability not listed hides the control in every state. The facts
        // of the last hello stay through a drop.
        if let facts, !facts.offers(act.capability) { return .leftOut }
        switch self {
        case .reading:
            // The service refuses exactly these with `not_ready` now, and the
            // owner should not press for a refusal.
            return act.safeMode == "refused" ? .disabled(self) : .yes
        case .safeMode:
            return whileInSafeMode(act)
        case .serving:
            return .yes
        case .notRunning:
            // Drawn from the reader: the composer stays, disabled; every other
            // control is left out, as the canvas leaves out "Undo".
            return isTheComposers(act) ? .disabled(self) : .leftOut
        case .notSetUp, .connecting, .starting, .reconnecting, .catchingUp, .notKnown,
            .cannotTalk:
            // A state this app does not know may refuse anything, so nothing is
            // offered in it.
            return .disabled(self)
        }
    }

    private func whileInSafeMode(_ act: CallRow) -> MaySend {
        switch act.safeMode {
        case "works": .yes
        case "kept": .kept
        // `refused`, and a value this app does not know.
        default: .disabled(self)
        }
    }
}

/// Whether the act is one the composer sends. The composer's two acts, a new
/// chat and a message in one, are the only ones safe mode keeps.
private func isTheComposers(_ act: CallRow) -> Bool {
    act.safeMode == "kept"
}
