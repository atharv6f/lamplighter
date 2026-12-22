// The set-up area's own words. The words of the key's form, of the search
// for a model and of the uses are the models page's.

import Words

/// The set-up area's words.
public enum SetUpWords {
    /// The welcome.
    public static let welcome: AppWords = "Welcome to Lamplighter"
    /// The press that sets it up.
    public static let getStarted: AppWords = "Get started"
    /// Under the press: closing the window does not stop it, which nothing on
    /// the screen shows.
    public static let runsBehind: AppWords =
        "Lamplighter keeps running after you close the window. You can quit it from the menu bar."
    /// When a step did not end well.
    public static let stepFailed: AppWords = "Couldn't set up Lamplighter"

    /// The page that asks for a first model.
    public static let model: AppWords = "Choose a model"
    /// The row that takes a key.
    public static let enterKey: AppWords = "Enter an API key"
    /// The row that lists the models on this Mac.
    public static let useThisMac: AppWords = "Use a model on this Mac"
    /// The way back.
    public static let back: AppWords = "Back"
    /// The way out with no model.
    public static let notNow: AppWords = "Not now"

    /// The page of the models on this Mac.
    public static let onThisMac: AppWords = "Models on this Mac"
    /// While they are looked for.
    public static let looking: AppWords = "Looking for models…"
    /// Makes the picked one the main model.
    public static let useModel: AppWords = "Use this model"

    /// The last page.
    public static let ready: AppWords = "You're all set"
    /// Goes back for one more account.
    public static let addAnother: AppWords = "Add another account"
    /// Leaves the set-up for a new chat.
    public static let startChat: AppWords = "Start a chat"
}
