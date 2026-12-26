// The words of the secrets page and of the page that adds a secret, as the
// canvas writes them, and the app's own for a secret not in the Keychain, a
// check, a removal's card and the scan.

import Words

/// The secrets page's words.
public enum SetSecretsWords {
    /// The page's title.
    public static let title: AppWords = "Secrets"
    /// The line under the title.
    public static let lead: AppWords =
        "Kept in your Mac's Keychain. A secret is typed once and never shown again, "
        + "and no tool and no model ever sees one."
    /// A row's control that asks the service to check the secret.
    public static let check: AppWords = "Check"
    /// A row's control that opens the page that adds a secret, while set.
    public static let replace: AppWords = "Replace"
    /// A row's control that opens it, while not set.
    public static let add: AppWords = "Add"
    /// A row's control that removes the secret, after its card.
    public static let remove: AppWords = "Remove"
    /// Under a secret's use, while it is not in the Keychain.
    public static let notSet: AppWords = "Not in the Keychain"
    /// After a check that worked, before when.
    public static let works: AppWords = "Works. Checked"
    /// After a check that read the secret and had no form to check it by,
    /// before when.
    public static let inKeychain: AppWords = "Found in the Keychain. Checked"
    /// After a check that did not work, before when.
    public static let doesNotWork: AppWords = "Did not work when checked"
    /// The card before a removal.
    public static let removeCard: AppWords =
        "This takes it out of your Mac's Keychain. Lamplighter cannot use it until "
        + "you add it again."
    /// While the removal runs.
    public static let removing: AppWords = "Removing"
    /// When the removal ended well.
    public static let removed: AppWords = "Removed from the Keychain."
    /// The control under the rows.
    public static let addSecret: AppWords = "Add a secret"
    /// The scan's control.
    public static let scan: AppWords = "Look for a secret in saved data"
    /// While the scan runs.
    public static let scanning: AppWords = "Looking in saved data"
    /// The scan's line when it found nothing, after the places it looked in.
    public static let noTrace: AppWords = "No trace of any secret."
    /// Before the places a scan looked in.
    public static let lookedIn: AppWords = "Looked in:"
    /// Before what a scan found.
    public static let found: AppWords = "Found a form of a secret in saved data:"
    /// A scan that was stopped.
    public static let scanStopped: AppWords = "The look was stopped."
    /// The row that points to Connections.
    public static let signIns: AppWords = "Sign-ins"
    /// Under it.
    public static let signInsDetail: AppWords =
        "Your accounts' and web sites' sign-ins are kept in the Keychain too. "
        + "You make and end them in Connections."
    /// After a step, while the service was not told.
    public static let notTold: AppWords = "Lamplighter has not been told yet."
    /// The control that tells it.
    public static let tellNow: AppWords = "Tell it now"
}

/// The words of the page that adds a secret.
public enum SecretAddWords {
    /// The page's title.
    public static let title: AppWords = "Add a secret"
    /// The line under the title.
    public static let lead: AppWords =
        "What you type here goes straight into your Mac's Keychain. It is never shown "
        + "again, here or anywhere, and no tool and no model ever sees it."
    /// The picker's row.
    public static let which: AppWords = "Which secret"
    /// The field's row.
    public static let value: AppWords = "Its value"
    /// Under it.
    public static let valueDetail: AppWords = "Typed once. Nothing is kept by the app."
    /// The field, for a reader of the screen.
    public static let field: AppWords = "Secret value"
    /// The control that runs the step.
    public static let save: AppWords = "Save to the Keychain"
    /// While the step runs.
    public static let saving: AppWords = "Saving"
    /// The group after a save.
    public static let checkGroup: AppWords = "Check"
    /// What the service found, by case, with its mark.
    public static let foundWorks: AppWords = "Found in the Keychain, and it works."
    /// The secret is there and did not work.
    public static let foundDoesNotWork: AppWords =
        "Found in the Keychain, and it did not work when checked."
    /// The secret is there and was not checked.
    public static let foundNotChecked: AppWords = "Found in the Keychain. Not checked yet."
    /// The secret is not there.
    public static let missing: AppWords = "Not found in the Keychain."
    /// The mark beside a secret found.
    public static let foundMark: AppWords = "Found"
    /// The mark beside a secret that is there and did not work.
    public static let refusedMark: AppWords = "Doesn't work"
    /// The mark beside a secret not found.
    public static let missingMark: AppWords = "Missing"
    /// The scan's row.
    public static let savedData: AppWords = "Saved data"
    /// Under it, before a look.
    public static let savedDataDetail: AppWords =
        "Looks for any form of a secret written into what Lamplighter saved. It can miss a "
        + "form it does not know."
    /// The scan's control before a look.
    public static let look: AppWords = "Look"
    /// The scan's control after a look.
    public static let lookAgain: AppWords = "Look again"
}
