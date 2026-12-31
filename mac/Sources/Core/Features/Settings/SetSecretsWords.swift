// The words of the secrets page and of the page that adds a secret, as the
// canvas writes them, and the app's own for a secret not in the Keychain, a
// check, a removal's card and the scan.

import Words

/// The secrets page's words.
public enum SetSecretsWords {
    /// The page's title.
    public static let title: AppWords = "Saved keys"
    /// The line under the title.
    public static let lead: AppWords =
        "They're in your Mac's Keychain. No model and no tool sees them."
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
    public static let doesNotWork: AppWords = "Didn't work when checked"
    /// The card before a removal.
    public static let removeCard: AppWords =
        "It's taken out of your Mac's Keychain. Lamplighter can't use it until you "
        + "add it again."
    /// While the removal runs.
    public static let removing: AppWords = "Removing"
    /// When the removal ended well.
    public static let removed: AppWords = "Removed from the Keychain"
    /// The control under the rows.
    public static let addSecret: AppWords = "Add a key"
    /// The scan's control.
    public static let scan: AppWords = "Look for keys in saved data"
    /// While the scan runs.
    public static let scanning: AppWords = "Looking in saved data"
    /// The scan's line when it found nothing, after the places it looked in.
    public static let noTrace: AppWords = "No key was found."
    /// Before the places a scan looked in.
    public static let lookedIn: AppWords = "Looked in:"
    /// Before what a scan found.
    public static let found: AppWords = "Found a form of a key in saved data:"
    /// A scan that was stopped.
    public static let scanStopped: AppWords = "Stopped"
    /// The row that points to Connections.
    public static let signIns: AppWords = "Sign-ins"
    /// Under it.
    public static let signInsDetail: AppWords =
        "Your accounts' sign-ins are in the Keychain too"
    /// After a step, while the service was not told.
    public static let notTold: AppWords = "Lamplighter hasn't been told yet"
    /// The control that tells it.
    public static let tellNow: AppWords = "Tell it now"
}

/// The words of the page that adds a secret.
public enum SecretAddWords {
    /// The page's title.
    public static let title: AppWords = "Add a key"
    /// The line under the title.
    public static let lead: AppWords =
        "It goes straight into your Mac's Keychain, and isn't shown again."
    /// The picker's row.
    public static let which: AppWords = "Which key"
    /// The field's row.
    public static let value: AppWords = "Its value"
    /// Under it.
    public static let valueDetail: AppWords = "The app keeps no copy"
    /// The field, for a reader of the screen.
    public static let field: AppWords = "The key"
    /// The control that runs the step.
    public static let save: AppWords = "Save to the Keychain"
    /// While the step runs.
    public static let saving: AppWords = "Saving"
    /// The group after a save.
    public static let checkGroup: AppWords = "Check"
    /// What the service found, by case, with its mark.
    public static let foundWorks: AppWords = "It's in the Keychain, and it works"
    /// The secret is there and did not work.
    public static let foundDoesNotWork: AppWords =
        "It's in the Keychain, but didn't work when checked"
    /// The secret is there and was not checked.
    public static let foundNotChecked: AppWords = "It's in the Keychain. Not checked yet."
    /// The secret is not there.
    public static let missing: AppWords = "Not in the Keychain"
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
        "Looks for any form of a key in what Lamplighter saved. It can miss a form it "
        + "doesn't know."
    /// The scan's control before a look.
    public static let look: AppWords = "Look"
    /// The scan's control after a look.
    public static let lookAgain: AppWords = "Look again"
}
