// The developer settings page's words, as the canvas writes them, and the
// app's own for a port that cannot be sent and for something that did not
// open.

import Words

/// The developer page's words.
public enum SetDeveloperWords {
    /// The page's title.
    public static let title: AppWords = "Developer"
    /// The app's one switch on the page.
    public static let showDeveloper: AppWords = "Show Developer in the side menu"
    /// Under it.
    public static let showDeveloperDetail: AppWords =
        "Tools to look into a run, the evidence behind the safety claims, and parts to swap."
    /// The second group's label.
    public static let traces: AppWords = "Traces"
    /// The trace viewer's name.
    public static let phoenix: AppWords = "Phoenix"
    /// Under it.
    public static let phoenixDetail: AppWords =
        "Shows each run step by step: what the model was sent, what it answered and what each "
        + "tool did. All of it stays on this Mac."
    /// The viewer answers now.
    public static let answering: AppWords = "Answering"
    /// The viewer does not answer now.
    public static let notAnswering: AppWords = "Not answering"
    /// The settings hold no port, so traces are off.
    public static let tracesOff: AppWords = "Off"
    /// The control that opens the viewer in the browser.
    public static let openPhoenix: AppWords = "Open Phoenix"
    /// The port's row.
    public static let address: AppWords = "Phoenix's address"
    /// Under it.
    public static let addressDetail: AppWords =
        "Always on this Mac. Only the port can change, for when another program took 6006."
    /// Before the port's field: the one host the address can have.
    public static let host: AppWords = "127.0.0.1 :"
    /// The port's field, for a reader of the screen.
    public static let portField: AppWords = "Phoenix port"
    /// A typed port that is not a port.
    public static let portRange: AppWords = "A port is a whole number from 1 to 65535."
    /// The third group's label.
    public static let files: AppWords = "Files"
    /// The settings file's row.
    public static let settingsFile: AppWords = "Settings file"
    /// Under it.
    public static let settingsFileDetail: AppWords = "Every setting in the app is a line in it."
    /// The control that shows the file in Finder.
    public static let showInFinder: AppWords = "Show in Finder"
    /// The trial copy's row.
    public static let trialCopy: AppWords = "Trial copy"
    /// Under it.
    public static let trialCopyDetail: AppWords =
        "A second Lamplighter to try things on, with its own data"
    /// When macOS did not open what was pressed.
    public static let notOpened: AppWords = "macOS could not open it."
}
