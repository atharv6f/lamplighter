// The menu bar's panel's own words, as the canvas writes them.

import Words

/// The panel's words.
public enum MenuBarWords {
    /// The ask field's prompt, and what VoiceOver calls it.
    public static let ask: AppWords = "Ask Lamplighter"
    /// What VoiceOver calls the ask field's send.
    public static let send: AppWords = "Send"
    /// The heading over what needs the owner.
    public static let needsYou: AppWords = "Needs you"
    /// The heading over the work under way.
    public static let working: AppWords = "Working"
    /// What VoiceOver says for a working row's round "Stop".
    public static let stop: AppWords = "Stop"
    /// Under the keep-here switch's title, while on.
    public static let on: AppWords = "On"
    /// Under it, while off.
    public static let off: AppWords = "Off"
    /// The foot's link to the main window.
    public static let open: AppWords = "Open"
    /// Between the state's word and the next job: "Running. Next: ".
    public static let next: AppWords = ". Next: "
    /// Between the next job's name and its time.
    public static let at: AppWords = " at "
}
