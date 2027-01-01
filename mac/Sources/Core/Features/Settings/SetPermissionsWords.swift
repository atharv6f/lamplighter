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
        .readFiles: "Read files in folders you've allowed",
        .changeFiles: "Change files in folders you've allowed",
        .readWebsites: "Read websites",
        .saveDrafts: "Save drafts and private events",
        .runCommands: "Run commands",
    ])
    /// Where the owner's rules treat parts of one kind differently.
    public static let mixed: AppWords = "Mixed"
    /// What always asks, whatever the owner's rules say.
    public static let alwaysAsks: [AppWords] = ["Send, post or share", "Delete for good"]
    /// Under what each kind may do, since "Ask" there doesn't stop a job.
    public static let jobs: AppWords =
        "Jobs don't stop to ask. Your yes to a job covers what it reads and what it does in its "
        + "work folder. Never still stops it."
    /// What VoiceOver says at the right of those, where a fingerprint is drawn.
    public static let askWithTouch: AppWords = "Ask, with Touch ID"
    /// The group of what the owner said yes to for good.
    public static let alwaysAllowed: AppWords = "Always allowed"
    /// The group of the owner's rules that ask or refuse.
    public static let yourRules: AppWords = "Your rules"
    /// Before an opened folder's name.
    public static let folder: AppWords = "The folder"
    /// After an opened folder's name: what may be done in it.
    public static let access = WordTable<FolderAccess>([
        .read: "read only",
        .change: "read and change",
    ])
    /// Takes back what a row allows, or takes away a rule.
    public static let remove: AppWords = "Remove"
}
