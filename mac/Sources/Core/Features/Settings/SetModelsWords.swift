// The models page's words, as the canvas writes them on "SetModels" and
// "SetModelsLocal", and the app's own for the two choices the canvas does
// not name and for routes written by hand.

import LinkRecords
import Words

/// The models page's words.
public enum SetModelsWords {
    /// The page's title.
    public static let title: AppWords = "Models"
    /// The first group's label.
    public static let onThisMac: AppWords = "On this Mac"
    /// Under a model on this Mac.
    public static let localDetail: AppWords = "Costs nothing per use and keeps the work here."
    /// A model on this Mac that answers.
    public static let answering: AppWords = "Answering"
    /// A model on this Mac that does not.
    public static let notAnswering: AppWords = "Not answering"
    /// Before the time it stopped.
    public static let since: AppWords = "since"
    /// The row that opens "Try another model".
    public static let tryAnother: AppWords = "Try another model"
    /// Under it.
    public static let tryAnotherDetail: AppWords =
        "Measure one on your own past requests before you switch"
    /// The second group's label.
    public static let paid: AppWords = "Paid"
    /// The switch.
    public static let usePaid: AppWords = "Use a paid model"
    /// Under it, while on.
    public static let usePaidDetail: AppWords =
        "A model on Anthropic's API, reached over the internet."
    /// Under it, while off.
    public static let usePaidOff: AppWords = "Off. Nothing is missing without one."
    /// The key's row.
    public static let key: AppWords = "Key"
    /// Under it, while the key is in the Keychain.
    public static let keySet: AppWords = "Saved in your Mac's Keychain. It is never shown."
    /// Under it, while it is not.
    public static let keyMissing: AppWords =
        "Not in your Mac's Keychain. The paid model cannot answer without it."
    /// The key's control.
    public static let replace: AppWords = "Replace"
    /// The key's control while it is missing.
    public static let add: AppWords = "Add"
    /// The third group's label.
    public static let whichDoesTheWork: AppWords = "Which one does the work"
    /// The choice's row while a paid model is used.
    public static let notPrivate: AppWords = "Work that is not private"
    /// The choice's row while only this Mac's is.
    public static let allWork: AppWords = "All work"
    /// The fixed row for private work.
    public static let privateWork: AppWords = "Private chats and jobs"
    /// Its value.
    public static let alwaysThisMac: AppWords = "Always this Mac"
    /// The choice while only this Mac's is used.
    public static let thisMac: AppWords = "This Mac"
    /// The note while a paid model is used.
    public static let note: AppWords =
        "\"This Mac first\" starts on the model on this Mac and moves up only when that "
        + "model struggles."
    /// The note while only this Mac's is used.
    public static let localNote: AppWords =
        "No model call leaves this Mac, and no key or account is needed."
    /// The choice when the routes were written by hand into something else.
    public static let byHand: AppWords = "As written in the settings file"

    /// The choices of what does the work that is not private.
    public static let choice = WordTable<RouteChoice>([
        .thisMacOnly: "This Mac only",
        .thisMacFirst: "This Mac first, then paid",
        .paidOnly: "Paid only",
    ])
}
