// The general settings page's words: the canvas's own, and the cards the
// owner's build adds before its two steps.

import Ports
import Words

/// The general page's words, as the canvas writes them, and the cards the
/// owner's build adds before its two steps.
public enum SetGeneralWords {
    /// The page's title.
    public static let title: AppWords = "General"
    /// The first group's label.
    public static let thisMac: AppWords = "This Mac"
    /// The row the owner's build draws disabled.
    public static let keepRunning: AppWords = "Keep Lamplighter running"
    /// Under it.
    public static let keepRunningDetail: AppWords =
        "It starts when you log in and comes back after a crash."
    /// The switch that keeps this Mac from sleeping on power.
    public static let stayAwake: AppWords = "Keep working while plugged in"
    /// Under it.
    public static let stayAwakeDetail: AppWords =
        "Your Mac won't sleep on power, so jobs run on time"
    /// The app's switch for the lamp.
    public static let menuBar: AppWords = "Show in the menu bar"
    /// Under it.
    public static let menuBarDetail: AppWords =
        "What needs you and a way to stop work, without opening the app."
    /// The app's switch for notifications.
    public static let notify: AppWords = "Notify me when something needs me"
    /// Under it.
    public static let notifyDetail: AppWords = "A question, a failed job or safe mode."
    /// The zone's row.
    public static let zone: AppWords = "Time zone"
    /// The zone's one choice, and what the row shows when it is this Mac's.
    public static let sameAsThisMac: AppWords = "Same as this Mac"
    /// The row with no zone set, when every time is drawn in this Mac's zone.
    public static let zoneNotSet: AppWords = "Not set. Times are shown in this Mac's zone"
    /// The second group's label.
    public static let lamplighter: AppWords = "Lamplighter"
    /// The version's row.
    public static let appVersion: AppWords = "App version"
    /// After the checkout's revision on the version's row.
    public static let builtHere: AppWords = ". This copy was built on this Mac"
    /// The version row's control.
    public static let checkNow: AppWords = "Check now"
    /// The switch the owner's build draws off and disabled.
    public static let checksByItself: AppWords = "Check for new versions by itself"
    /// Under it, as the canvas writes it.
    public static let checksByItselfDetail: AppWords =
        "Off. When on, it asks Lamplighter's update page now and then, "
        + "and tells you before installing anything."
    /// The last row, and its control.
    public static let uninstall: AppWords = "Uninstall"
    /// Under it.
    public static let uninstallDetail: AppWords = "Your saved data stays where it is."

    /// The card before an update, which closes what the owner looks at.
    public static let updateCard: AppWords =
        "Updating takes a few minutes. Then Lamplighter restarts and this app reopens."

    /// Why the update waits, by what runs now. None when nothing does.
    public static func updateWaits(chats: Int, jobs: Int) -> AppWords? {
        switch (chats, jobs) {
        case (0, 0): nil
        case (1, 0): "Can't update while a chat is running"
        case (_, 0): "Can't update while chats are running"
        case (0, 1): "Can't update while a job is running"
        case (0, _): "Can't update while jobs are running"
        default: "Can't update while chats and jobs are running"
        }
    }
    /// The card's control that runs the update.
    public static let updateConfirm: AppWords = "Update and restart"
    /// The card before uninstalling, with the canvas's own line in it.
    public static let uninstallCard: AppWords =
        "Lamplighter stops, and no longer starts when you log in. "
        + "Your saved data stays where it is."
    /// While the update runs.
    public static let updating: AppWords = "Updating. This takes a few minutes."
    /// While Lamplighter is uninstalled.
    public static let uninstalling: AppWords = "Uninstalling"
    /// When the update ended well, by what its result says it did.
    public static func updated(_ stage: SettingsStepStage) -> AppWords {
        if stage.done("new_app") { return "Updated. Reopen the app to use the new version." }
        return stage.done("updated") ? "Updated" : "You have the newest version"
    }
    /// The control that opens the new app, for an update that ended while the
    /// owner was on another page, or had a message they had not sent.
    public static let reopen: AppWords = "Reopen"
    /// Beside it, while there is such a message.
    public static let losesUnsent: AppWords = "Reopening deletes the message you haven't sent."
    /// When macOS did not open it.
    public static let notReopened: AppWords =
        "The app couldn't reopen. Quit Lamplighter and open it again."
    /// When uninstalling ended well.
    public static let uninstalled: AppWords =
        "Uninstalled. Lamplighter no longer runs. Your saved data stays where it is."

    /// Under the switch while macOS asks. It asks in a notification, which is
    /// easy to miss, not in a window.
    public static let notifyAsking: AppWords =
        "macOS asks in a notification at the top right of the screen. Choose Allow there."

    /// What the page says when macOS did not allow notifications, and nothing
    /// when it did.
    public static func notifyRefused(_ answer: NotificationPermission) -> AppWords? {
        switch answer {
        case .allowed: nil
        case .refused:
            "macOS did not allow notifications. "
                + "You can allow them in System Settings, under Notifications."
        case .notPossible: "This copy of Lamplighter cannot show notifications on this Mac."
        }
    }
}
