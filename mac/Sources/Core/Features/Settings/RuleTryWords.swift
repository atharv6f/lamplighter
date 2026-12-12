// The words of "Try a rule", as the canvas writes them, with the counts'
// details in the app's words where the contract says what each count is.

import Words

/// The words of "Try a rule".
public enum RuleTryWords {
    /// The page's title.
    public static let title: AppWords = "Try a rule"
    /// On the page opened with no rule to try.
    public static let noRule: AppWords =
        "There is no rule to try. Add one from Permissions, with \"Add a rule\"."
    /// The rule's label.
    public static let theRule: AppWords = "The rule"
    /// The label over the counts, with how many questions were looked at.
    public static func triedAgainst(_ count: AppWords) -> AppWords {
        "Tried against your last \(count) questions"
    }
    /// The first count.
    public static let wouldRemove: AppWords = "Questions it would have removed"
    /// Under it, while there are some.
    public static func saidYes(_ count: Int) -> AppWords {
        count == 1 ? "You said yes to it." : "You said yes to all \(countWords(count))."
    }
    /// The second count.
    public static let stillAsk: AppWords = "Would still have asked"
    /// Under it, while there are some.
    public static let stillAskDetail: AppWords =
        "A fixed rule or the stronger confirmation asks them anyway."
    /// The third count.
    public static let againstANo: AppWords = "Would have allowed something you said no to"
    /// The control that adds the rule.
    public static let add: AppWords = "Add this rule"
    /// The control that goes back.
    public static let notNow: AppWords = "Not now"
    /// Under the controls.
    public static let neverOffered: AppWords =
        "A rule like this is never offered for the three fixed rules, for an action that "
        + "cannot be undone, or for anything after outside text."
    /// Over the service's reason when the rule can never be added.
    public static let cannotAdd: AppWords = "This rule cannot be added."
}
