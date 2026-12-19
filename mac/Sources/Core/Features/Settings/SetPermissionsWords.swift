// The permissions page's words, as the canvas writes them on
// "SetPermissions", and the app's own for the two modes the canvas does
// not describe and for the form that adds a rule.

import LinkRecords
import Words

/// The permissions page's words.
public enum SetPermissionsWords {
    /// The page's title.
    public static let title: AppWords = "Permissions"
    /// The mode's row.
    public static let newChat: AppWords = "A new chat starts in"
    /// Under the mode's row, for each mode the app knows.
    public static let modeDetail: [PermissionMode: AppWords] = [
        .auto:
            "Auto goes ahead with reads, file changes it can undo, and commands kept inside "
            + "the work folder with their undo saved first. Everything else follows your rules.",
        .ask: "Ask goes ahead with reads and asks before every change. Your rules still hold.",
        .readOnly:
            "Read only goes ahead with reads and refuses every change without asking. "
            + "Your rules still hold.",
    ]
    /// Under the mode's group.
    public static let modeNote: AppWords =
        "Change the mode of one chat in the box you type in. A job carries its own. A mode "
        + "only adds questions or refusals to your rules, never removes one, and there is "
        + "no mode that never asks."
    /// The rules' group.
    public static let yourRules: AppWords = "Your rules"
    /// The row that opens the form.
    public static let addRule: AppWords = "Add a rule"
    /// Under it.
    public static let addRuleDetail: AppWords = "Try it against your past questions first"
    /// In a rule's menu, below the three decisions.
    public static let removeRule: AppWords = "Remove this rule"
    /// Under the rules' group.
    public static let rulesNote: AppWords =
        "A rule holds in every mode. When rules disagree, the strictest wins."
    /// The group of rules the service offers.
    public static let offered: AppWords = "Offered for a yes you keep giving"
    /// The fixed rules' group.
    public static let fixed: AppWords = "The three fixed rules"
    /// Under it.
    public static let fixedNote: AppWords =
        "Nobody can change these, in any mode: not you from the app, and never Lamplighter."
    /// The stronger confirmation's group.
    public static let stronger: AppWords = "The stronger confirmation"
    /// Its first row.
    public static let pressNotEnough: AppWords = "When a press is not enough"
    /// Under it.
    public static let pressNotEnoughDetail: AppWords =
        "For anything that cannot be undone, anything sent off this Mac after outside text, "
        + "and anything that adds standing power: setting up or widening a job, keeping a "
        + "skill Lamplighter wrote, putting a change in use or going back to an earlier one. "
        + "Here it is Touch ID or your Mac's password, given for that one question."
    /// Its second row.
    public static let pressEnough: AppWords = "When a press is enough"
    /// Under it.
    public static let pressEnoughDetail: AppWords =
        "Taking power away: pausing or removing a job, lowering a limit, making something "
        + "private, withdrawing a change."
    /// Under the group.
    public static let strongerNote: AppWords = "It holds in every mode."
    /// After it, while the service takes the phone's code.
    public static let strongerByCode: AppWords =
        "On the phone it is a four-digit code typed for that one question."
    /// After it, once the service takes only this Mac's signature.
    public static let strongerOnThisMacOnly: AppWords =
        "It cannot be given on the phone, only on this Mac."
    /// The instructions' group.
    public static let instructions: AppWords = "Instructions"
    /// Its row.
    public static let standing: AppWords = "Your standing instructions"
    /// Under it.
    public static let standingDetail: AppWords =
        "Words the model reads every time, such as \"Be brief\". It usually follows them. "
        + "A rule is enforced, and these are not."
    /// While the owner has written none.
    public static let noInstructions: AppWords = "You have written none."
    /// The row's control.
    public static let edit: AppWords = "Edit"
    /// The control that saves what was typed.
    public static let save: AppWords = "Save"

    /// The form's control that opens "Try a rule".
    public static let tryIt: AppWords = "Try it"
    /// The form's label for what the rule decides.
    public static let decides: AppWords = "It decides"
    /// The form's label for what the rule is for.
    public static let isFor: AppWords = "It is for"
}
