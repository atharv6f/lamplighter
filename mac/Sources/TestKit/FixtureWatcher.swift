// The main source's state as a fixture writes it: a word, such as "serving",
// or a word with what it holds, such as {"not_running": {"since": "..."}}.

import Core
import LinkRecords

/// The watcher's state read from a fixture.
public struct FixtureWatcher: Decodable, Sendable, Equatable {
    /// The state.
    public let state: WatcherState

    /// Whether the store holds what the stream has caught up to, in this
    /// state.
    public var caughtUp: Bool {
        switch state {
        case .reading, .serving, .safeMode, .notKnown: true
        default: false
        }
    }

    private enum CodingKeys: String, CodingKey {
        case notRunning = "not_running"
        case notKnown = "not_known"
        case versionNotSpoken = "version_not_spoken"
        case wrongRole = "wrong_role"
    }

    private enum NotRunningKeys: String, CodingKey {
        case since
    }

    /// Reads the state. The states with a value: `not_running` with
    /// `since`, `not_known` with the status's value, and the reasons the app
    /// cannot talk to the service that carry one, `version_not_spoken` with
    /// the service's text and `wrong_role` with the role it gave.
    public init(from decoder: any Decoder) throws {
        if let word = try? decoder.singleValueContainer().decode(String.self) {
            guard let state = Self.states[word] else {
                throw DecodingError.dataCorrupted(
                    .init(codingPath: decoder.codingPath, debugDescription: "No state \(word)"))
            }
            self.state = state
            return
        }
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        if fields.contains(.notRunning) {
            let since = try fields.nestedContainer(
                keyedBy: NotRunningKeys.self, forKey: .notRunning)
            state = .notRunning(since: try since.decode(Time.self, forKey: .since))
        } else if fields.contains(.notKnown) {
            state = .notKnown(try fields.decode(ServiceState.self, forKey: .notKnown))
        } else if fields.contains(.versionNotSpoken) {
            let text = try fields.decode(MarkedText.self, forKey: .versionNotSpoken)
            state = .cannotTalk(.versionNotSpoken(text))
        } else {
            state = .cannotTalk(.wrongRole(try fields.decode(LinkRole.self, forKey: .wrongRole)))
        }
    }

    /// The states a word names alone.
    private static let states: [String: WatcherState] = [
        "never_ran": .notSetUp(.neverRan),
        "connecting": .connecting,
        "starting": .starting,
        "reconnecting": .reconnecting,
        "catching_up": .catchingUp,
        "reading": .reading,
        "serving": .serving,
        "safe_mode": .safeMode,
        "no_answers": .cannotTalk(.noAnswers),
        "unreadable": .cannotTalk(.unreadable),
    ]
}
