// The words a control that sends an act says while the service's state
// turns it off. Every page uses these, so a control says why it is off in
// the same words wherever it is drawn.

import Words

extension WatcherState {
    /// Why a control that sends an act is off in this state, in the words
    /// the lamp and the composer use for it.
    public var controlsOffWords: AppWords {
        switch self {
        case .starting: "Waiting for Lamplighter to start"
        case .connecting: "Connecting"
        case .reconnecting: "Reconnecting"
        case .catchingUp: "Catching up"
        case .reading:
            "Lamplighter is checking runs that were cut off, so that nothing is done twice."
        case .safeMode: "Safe mode. Lamplighter takes your messages but does no work."
        case .notRunning: "Lamplighter is not running"
        case .notSetUp: "Lamplighter is not set up yet"
        case .cannotTalk: "Cannot talk to this Lamplighter"
        // Serving never turns a control off; a state this app does not know
        // does, and says so as the lamp does.
        case .serving, .notKnown: "In a state this app does not know"
        }
    }
}
