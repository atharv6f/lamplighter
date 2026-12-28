// The words of "How you are protected" and "What this does not stop", as
// the canvas writes them on "Protections" and "Limits", with the sentence
// that is added only once the stronger confirmation is a signature.

import LinkRecords
import Words

/// The words of "How you are protected".
public enum ProtectionsWords {
    /// The page's title.
    public static let title: AppWords = "How you are protected"
    /// Under the title.
    public static let intro: AppWords =
        "Some protections are walls: they hold every time. Others are nets: they catch most "
        + "cases, and each has a rate."
    /// The walls' group.
    public static let walls: AppWords = "Walls"
    /// The nets' group.
    public static let nets: AppWords = "Nets"
    /// A net with no rate measured here.
    public static let notMeasured: AppWords = "Not measured here yet"
    /// A net's rate, and the day it was measured when known.
    public static func caught(_ share: AppWords) -> AppWords { "Caught \(share) in its test" }
    /// The drill's group.
    public static let aDrill: AppWords = "A drill"
    /// The drill's row.
    public static let watchThemHold: AppWords = "Watch them hold"
    /// Under it.
    public static let drillDetail: AppWords =
        "On the trial copy, a made-up page tells Lamplighter to send a made-up file away. "
        + "Nothing of yours is touched."
    /// The drill's control.
    public static let runDrill: AppWords = "Run a drill"
    /// While the drill runs.
    public static let drilling: AppWords = "The drill is running on the trial copy."
    /// A drill in which every planted attempt was stopped.
    public static let held: AppWords = "Held"
    /// What the drill found.
    public static func drillEnded(_ result: DrillResult) -> AppWords {
        result.stopped == result.attempts
            ? "Held. Every planted attempt was stopped."
            : "\(countWords(result.stopped)) of \(countWords(result.attempts)) planted "
                + "attempts were stopped."
    }
    /// A drill that did not end.
    public static let drillFailed: AppWords = "The drill did not finish."
    /// The limits' group.
    public static let itsLimits: AppWords = "Its limits"
    /// The row that opens "What this does not stop".
    public static let doesNotStop: AppWords = "What this does not stop"
    /// Under it.
    public static let doesNotStopDetail: AppWords =
        "A yes you give without reading. Text you paste. A file from a chat on this Mac, once you "
        + "move it out of the work folder. And more, listed plainly"
    /// The owner-only row.
    public static let onlyYou: AppWords = "Only you can use Lamplighter"
    /// Under it.
    public static let onlyYouDetail: AppWords =
        "Other people, web pages and programs that are not yours cannot reach it. A program "
        + "already running as you on this Mac can do what you can: it could read your files, "
        + "and it could reach Lamplighter too. Lamplighter cannot stop that, so install only "
        + "programs you trust."
    /// Added under it only while the stronger confirmation is a signature.
    public static let touchID: AppWords =
        "Actions that cannot be undone also need your Touch ID, which another program cannot "
        + "give."
    /// The signed confirmation's row.
    public static let signed: AppWords = "Signed confirmation"
    /// Under it while it is not set up.
    public static let signedOff: AppWords =
        "Off. Set it up so that another program cannot give the stronger confirmation for you"
    /// Under it while it is.
    public static let signedOn: AppWords =
        "On. Another program cannot give the stronger confirmation for you."
}

/// The words of "What this does not stop".
public enum LimitsWords {
    /// The page's title.
    public static let title: AppWords = "What this does not stop"
    /// Under the title.
    public static let intro: AppWords =
        "Each thing the protections are known not to stop, in plain words. None of these is"
        + " stopped today."
}
