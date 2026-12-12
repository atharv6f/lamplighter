// The words of "Try another model", as the canvas writes them, the words of
// the measures and of the rule's answer the app knows, and its own for a
// comparison that runs or never ran. A measure or an answer this app does
// not know is shown as its own text in the mono typeface.

import Words

/// The words of "Try another model".
public enum ModelTestWords {
    /// The page's title.
    public static let title: AppWords = "Try another model"
    /// The line under the title.
    public static let lead: AppWords =
        "Measure a model on this Mac against 200 requests your own Lamplighter really sent. "
        + "The requests are your own messages. They go only to model servers on this Mac."
    /// The control drawn with no form: no call adds a model.
    public static let addModel: AppWords = "Add a model"
    /// Why it is disabled.
    public static let addModelNotYet: AppWords = "This cannot be done from the app yet"
    /// The group's label.
    public static let onYourRequests: AppWords = "On your own requests"
    /// Before the in-use model's figure.
    public static let inUse: AppWords = "The model in use:"
    /// A figure with no number.
    public static let notRunYet: AppWords = "Not run yet"
    /// The model was never compared.
    public static let never: AppWords = "Not compared yet."
    /// Before how many hard requirements it met.
    public static let requirements: AppWords = "Hard requirements met:"
    /// Before the rule's answer.
    public static let verdict: AppWords = "The fixed rule says:"
    /// Before when it ran.
    public static let ran: AppWords = "Measured"
    /// The control that starts the comparison.
    public static let run: AppWords = "Run it against the model in use, on the bench"
    /// While it runs.
    public static let running: AppWords = "Comparing. A day of steady use is part of it."
    /// The comparison was stopped.
    public static let stopped: AppWords = "The comparison was stopped. What it measured stays."
    /// The note at the foot.
    public static let note: AppWords =
        "The rule that picks a winner is fixed before any model is measured."

    /// The words of a measure, by the service's name for it.
    public static func measure(_ name: String) -> ShownValue {
        switch name {
        case "usable_replies": .words("Replies it could use")
        case "first_word_seconds": .words("Wait for its first word")
        case "tokens_per_second": .words("Speed")
        case "peak_memory": .words("Most memory used")
        case "steady_day": .words("A day of steady use")
        default: .notKnown(RecordText(name, look: .mono))
        }
    }

    /// The words of the fixed rule's answer.
    public static func verdict(_ answer: String) -> ShownValue {
        switch answer {
        case "better": .words("Better than the model in use")
        case "worse": .words("Worse than the model in use")
        case "no_clear_difference": .words("No clear difference")
        default: .notKnown(RecordText(answer, look: .mono))
        }
    }
}
