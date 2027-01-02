// The notifications page: what the owner is told of, and whether this Mac
// shows it. What they are told of is in the service's settings, so a chat can
// change it when asked. Whether this Mac shows it is the app's own switch.

import LinkRecords
import Observation
import Ports
import Words

/// The notifications page's words.
public enum SetNotificationsWords {
    /// The page's title.
    public static let title: AppWords = "Notifications"
    /// The first group's label.
    public static let tellMeWhen: AppWords = "Tell me when"
    /// The second group's label.
    public static let place: AppWords = "Where"
    /// The one place there is.
    public static let thisMac: AppWords = "This Mac"

    /// Under "This Mac" while macOS asks. It asks in a notification, which is
    /// easy to miss, not in a window.
    public static let asking: AppWords =
        "macOS is asking at the top right of the screen. Choose Allow there."

    /// What the page says when macOS did not allow notifications, and nothing
    /// when it did.
    public static func refused(_ answer: NotificationPermission) -> AppWords? {
        switch answer {
        case .allowed: nil
        case .refused: "Allow Lamplighter in System Settings, under Notifications"
        case .notPossible: "This copy of Lamplighter can't show notifications"
        }
    }
}

/// One thing the owner may be told of.
public struct SetNotificationsRow: Sendable, Equatable {
    /// The kind of thing.
    public let kind: AlertKind
    /// What happened.
    public let words: AppWords
    /// Whether they are told.
    public let on: Bool
}

/// The notifications page.
public struct SetNotificationsState: Sendable, Equatable {
    /// What the owner may be told of, in the canvas's order. Empty until the
    /// settings are read.
    public let tellMeWhen: [SetNotificationsRow]
    /// Whether those switches may be flipped now.
    public let flip: MaySend
    /// Whether this Mac shows notifications.
    public let thisMac: Bool
    /// The note under "This Mac": where macOS asks while it asks, then what it
    /// said when it did not allow them.
    public let note: AppWords?
}

/// The page from the owner's settings, the app's switches and its own presses.
@MainActor public func setNotificationsState(
    settings: OwnerSettings?, flip: MaySend, switches: AppSwitches,
    presses: SetNotificationsPresses
) -> SetNotificationsState {
    SetNotificationsState(
        tellMeWhen: settings.map { settings in
            tellMeWhen.map { kind, words in
                SetNotificationsRow(kind: kind, words: words, on: kind.isOn(in: settings))
            }
        } ?? [],
        flip: flip,
        thisMac: switches.value(of: .notifyMe),
        note: presses.askingMacOS
            ? SetNotificationsWords.asking
            : presses.answer.flatMap(SetNotificationsWords.refused))
}

private let tellMeWhen: [(AlertKind, AppWords)] = [
    (.question, "It needs my answer"),
    (.jobTrouble, "A job can't do its work"),
    (.jobNews, "A job has something to tell me"),
    (.longAnswer, "A long answer is ready"),
]

/// What flipping a kind's switch sends. Nil for a kind that has none.
private func flipped(_ kind: AlertKind, _ on: Bool, rev: Rev) -> SettingsSetParams? {
    switch kind {
    case .question: SettingsSetParams(tellQuestions: on, rev: rev)
    case .jobTrouble: SettingsSetParams(tellJobTrouble: on, rev: rev)
    case .jobNews, .found: SettingsSetParams(tellJobNews: on, rev: rev)
    case .longAnswer: SettingsSetParams(tellLongAnswers: on, rev: rev)
    case .safeMode, .keyChanged: nil
    }
}

/// The notifications page's presses, kept while the page is open.
@MainActor @Observable public final class SetNotificationsPresses {
    /// What macOS said the last time the owner turned notifications on.
    public private(set) var answer: NotificationPermission?
    /// Whether macOS is asking the owner now, after the switch was turned on.
    public private(set) var askingMacOS = false
    /// The act that sets what the owner is told of. None on a source that
    /// takes no act.
    public let telling: ActControl<SettingsSetParams, SettingsSetReturns>?
    @ObservationIgnored private let alerting: Alerting?

    /// The presses of a page. `alerting` is the main source's, where the app
    /// raises notifications at all.
    public init(acts: ActRunner?, alerting: Alerting?) {
        telling = acts?.control(for: Calls.settingsSet)
        self.alerting = alerting
    }

    /// The owner flipped one of the things they are told of. It is sent with
    /// the settings' mark as the page drew it, as every setting is.
    public func tell(
        _ kind: AlertKind, _ on: Bool, shownRev: Rev,
        stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        guard let change = flipped(kind, on, rev: shownRev) else { return }
        await telling?.press(change, stillAsShown: stillAsShown)
    }

    /// The owner flipped "This Mac". Turning it on asks macOS first, and the
    /// switch stays off unless macOS allows them.
    public func thisMac(_ on: Bool) async {
        guard on else {
            alerting?.turnOff()
            answer = nil
            return
        }
        guard let alerting else {
            answer = .notPossible
            return
        }
        askingMacOS = true
        answer = await alerting.turnOn()
        askingMacOS = false
    }
}
