// The notifications page: what the owner is told of, and whether this Mac
// shows it. Every switch here is the app's own and changes nothing in the
// service.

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
    /// Its switch.
    public let setting: AppSetting
    /// What happened.
    public let words: AppWords
    /// Whether they are told.
    public let on: Bool
}

/// The notifications page.
public struct SetNotificationsState: Sendable, Equatable {
    /// What the owner may be told of, in the canvas's order.
    public let tellMeWhen: [SetNotificationsRow]
    /// Whether this Mac shows notifications.
    public let thisMac: Bool
    /// The note under "This Mac": where macOS asks while it asks, then what it
    /// said when it did not allow them.
    public let note: AppWords?
}

/// The page from the app's switches and its own presses.
@MainActor public func setNotificationsState(
    switches: AppSwitches, presses: SetNotificationsPresses
) -> SetNotificationsState {
    SetNotificationsState(
        tellMeWhen: tellMeWhen.map { setting, words in
            SetNotificationsRow(setting: setting, words: words, on: switches.value(of: setting))
        },
        thisMac: switches.value(of: .notifyMe),
        note: presses.askingMacOS
            ? SetNotificationsWords.asking
            : presses.answer.flatMap(SetNotificationsWords.refused))
}

private let tellMeWhen: [(AppSetting, AppWords)] = [
    (.tellQuestions, "It needs my answer"),
    (.tellJobTrouble, "A job can't do its work"),
    (.tellJobNews, "A job has something to tell me"),
    (.tellLongAnswers, "A long answer is ready"),
]

/// The notifications page's presses, kept while the page is open.
@MainActor @Observable public final class SetNotificationsPresses {
    /// What macOS said the last time the owner turned notifications on.
    public private(set) var answer: NotificationPermission?
    /// Whether macOS is asking the owner now, after the switch was turned on.
    public private(set) var askingMacOS = false
    @ObservationIgnored private let switches: AppSwitches
    @ObservationIgnored private let alerting: Alerting?

    /// The presses of a page. `alerting` is the main source's, where the app
    /// raises notifications at all.
    public init(switches: AppSwitches, alerting: Alerting?) {
        self.switches = switches
        self.alerting = alerting
    }

    /// The owner flipped one of the things they are told of.
    public func tell(_ setting: AppSetting, _ on: Bool) {
        switches.set(setting, to: on)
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
