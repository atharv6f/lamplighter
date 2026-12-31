// The words of "Work offline", on its page and wherever its
// switch is drawn.

import Words

/// The keep-here words.
public enum KeepHereWords {
    /// The switch's name, and the page's title.
    public static let title: AppWords = "Work offline"
    /// What the page says it is.
    public static let lead: AppWords =
        "One switch for every chat and every job. What needs the internet waits."
    /// The label over what it does.
    public static let whileOn: AppWords = "While it is on"
    /// What it does, each with the line under it.
    public static let holds: [(title: AppWords, detail: AppWords)] = [
        (
            "No online model is used",
            "The model on this Mac answers, or the work waits."
        ),
        (
            "No web page is read, no account tool is used, nothing is pushed",
            "Each run that needs one waits, with the reason."
        ),
        (
            "Your phone messages and the heartbeat still go out",
            "So you can still reach Lamplighter, and hear if it stops. Holding those too is a separate, stronger act."
        ),
    ]
    /// The label over the held work.
    public static let heldNow: AppWords = "Held now"
    /// At the right of a held row.
    public static let held: AppWords = "Held"
    /// Under the switch while it is off.
    public static let offLine: AppWords = "No online models, websites or accounts"

    /// Under the switch on the status page while it is on.
    static let onCardLine: AppWords = "On. Turn it off and held work goes on."
    /// Under the switch while it is on, after since when.
    static let onLine: AppWords = "Turn it off and held work goes on."
    /// Before when a held job's catch-up time ends.
    static let runsWhenOff: AppWords = "Held, not failed. It runs if you turn this off before "
}
