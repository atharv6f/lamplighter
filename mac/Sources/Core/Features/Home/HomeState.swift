// The home page in the service's state: the composer's words and whether it
// sends, and what the state means for a message sent now. "Main",
// "MainLocal", "Starting", "Reading", "SafeMode", "ModelDown",
// "ModelDownLocal" and the home under "Not running" are the canvas's; the
// states nobody drew follow the same rules.

import LinkRecords
import Words

/// What the home page draws.
public struct HomeState: Sendable, Equatable {
    /// What the state means for a message sent now, in place of the quiet
    /// line other areas draw. Nil when the state changes nothing.
    public let sentNow: AppWords?
    /// The words in the empty composer.
    public let prompt: AppWords
    /// Whether the composer sends a first message.
    public let composer: MaySend
}

/// The home page for the main source's state, the store it is drawn from,
/// and the model that chats or jobs miss.
@MainActor public func homeState(
    state: WatcherState, store: Store, modelDown: ModelDown? = nil
) -> HomeState {
    HomeState(
        sentNow: sentNow(state, modelDown: modelDown),
        prompt: prompt(state),
        composer: state.maySend(Calls.sessionStart.row, offered: store.facts))
}

private func prompt(_ state: WatcherState) -> AppWords {
    switch state {
    case .starting: "Waiting for Lamplighter to start"
    case .notRunning: "Start Lamplighter to send a message"
    case .safeMode: "Messages are kept until Lamplighter works again"
    default: "Ask for anything"
    }
}

/// What a message sent now meets: kept in safe mode, or ended at once while
/// no model can answer it. While another model does the rest, the
/// other areas' quiet line says what waits.
private func sentNow(_ state: WatcherState, modelDown: ModelDown?) -> AppWords? {
    let endsAtOnce = modelDown?.work == .stops || modelDown?.work == .onlyPrivateRuns
    return switch state {
    case .safeMode:
        "A message you send now is kept for later. No run starts, no job runs and no"
            + " waiting reply is sent until you leave safe mode."
    case .serving where endsAtOnce:
        "A message you send now is saved. Its run ends at once and says why, and nothing"
            + " is sent anywhere else."
    default: nil
    }
}
