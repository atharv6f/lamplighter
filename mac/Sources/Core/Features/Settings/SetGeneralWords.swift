// The general settings page's words: the canvas's own, and the cards the
// owner's build adds before its two steps.

import Ports
import Words

/// The general page's words, as the canvas writes them, and the cards the
/// owner's build adds before its two steps.
public enum SetGeneralWords {
    /// The page's title.
    public static let title: AppWords = "General"
    /// The app's own window at login.
    public static let openAtLogin: AppWords = "Open at login"
    /// Under it, while macOS waits for the owner.
    public static let allowLogin: AppWords =
        "Allow it in System Settings, under Login Items"
    /// The app's switch for the lamp.
    public static let menuBar: AppWords = "Show in the menu bar"
    /// The switch that keeps this Mac from sleeping on power.
    public static let stayAwake: AppWords = "Keep working while plugged in"
    /// Under it.
    public static let stayAwakeDetail: AppWords =
        "Your Mac won't sleep on power, so jobs run on time"
    /// The key that opens the app from any other app.
    public static let openFromAnyApp: AppWords = "Open from any app"
    /// That key, by its name.
    public static let optionSpace: AppWords = "Option Space"
    /// The choice of no key.
    public static let noKey: AppWords = "Off"
    /// The zone's row.
    public static let zone: AppWords = "Time zone"
    /// The zone's one choice.
    public static let sameAsThisMac: AppWords = "Same as this Mac"
    /// The row with no zone set, when every time is drawn in this Mac's zone.
    public static let zoneNotSet: AppWords = "Not set"
    /// The version's row, before the version itself.
    public static let version: AppWords = "Version"
    /// The version row's control.
    public static let checkNow: AppWords = "Check now"
    /// The row's control once a new version is known.
    public static let updateNow: AppWords = "Update now"
    /// The switch that lets new versions in by themselves.
    public static let updatesByItself: AppWords = "Update automatically"
    /// Under it.
    public static let updatesByItselfDetail: AppWords =
        "When you're away and nothing is running"
    /// While the list of versions is read.
    static let looking: AppWords = "Checking for a new version"
    /// When there is none.
    static let newest: AppWords = "You have the newest version"
    /// When the list could not be read.
    static let didNotLook: AppWords = "Couldn't check for a new version. Try again later."
    /// While one is fetched and put in.
    static let installing: AppWords = "Updating. Lamplighter reopens when it's done."
    /// After a version that did not start was taken out again.
    static let wentBack: AppWords =
        "A newer version didn't start on this Mac, so Lamplighter went back to this one. "
        + "You lost nothing."
    /// A version that waits.
    static func ready(_ version: AppVersion) -> AppWords {
        "Version " + numberWords(version) + " is ready"
    }
    /// A version that could not be put in.
    static func didNotInstall(_ version: AppVersion) -> AppWords {
        "Couldn't update to version " + numberWords(version) + ". This one still works."
    }
    /// The version's name, which the list gives, in digits and points only.
    private static func numberWords(_ version: AppVersion) -> AppWords {
        AppWords.joined(
            version.shown.split(separator: ".").compactMap { Int($0) }.map { "\($0)" },
            separator: ".")
    }
    /// The last row.
    public static let uninstallRow: AppWords = "Uninstall Lamplighter"
    /// The control of its card.
    public static let uninstall: AppWords = "Uninstall"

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
}
