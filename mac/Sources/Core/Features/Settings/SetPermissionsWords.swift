// The permissions page's words, as the canvas writes them, and the app's own
// for the owner's rules the canvas doesn't draw.

import LinkRecords
import Words

/// The permissions page's words.
public enum SetPermissionsWords {
    /// The page's title.
    public static let title: AppWords = "Permissions"
    /// Each kind of work the owner sets.
    public static let work = WordTable<PermissionKind>([
        .readFiles: "Read files",
        .changeFiles: "Edit files",
        .readWebsites: "Browse websites",
        .saveDrafts: "Save drafts and private events",
        .runCommands: "Run commands in the work folder",
    ])
    /// Where the owner's rules treat parts of one kind differently.
    public static let mixed: AppWords = "Mixed"
    /// What always asks, whatever the owner's rules say.
    public static let alwaysAsks: [AppWords] = [
        "Access new folders", "Send, post or share", "Delete permanently",
    ]
    /// The row that says which approvals macOS asks the owner to confirm.
    public static let authentication: AppWords = "Require authentication"
    /// Which those are.
    public static let authenticationChoice = WordTable<Authentication>([
        .sensitive: "Sensitive actions",
        .all: "All approvals",
        .never: "Never",
    ])
    /// Under it: what counts as sensitive.
    public static let sensitiveActions: AppWords =
        "Sensitive actions: permanent deletion, automatic sending by jobs, new permissions"
    /// Under what each kind may do, since "Ask" there doesn't stop a job.
    public static let jobs: AppWords =
        "Jobs don't stop to ask. Your yes to a job covers what it reads and what it does in its "
        + "work folder. Never still stops it."
    /// The group of what the owner said yes to for good.
    public static let alwaysAllowed: AppWords = "Always allowed"
    /// The group of the owner's rules that ask or refuse.
    public static let yourRules: AppWords = "Your rules"
    /// The group of the opened folders.
    public static let folders: AppWords = "Folder access"
    /// Under an opened folder's name: what may be done in it.
    public static let access = WordTable<FolderAccess>([
        .read: "Read only",
        .change: "Read and write",
    ])
    /// Takes back what a row allows, or takes away a rule.
    public static let remove: AppWords = "Remove"
}
