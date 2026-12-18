// The signed confirmation area's own words: the canvas's words for the key's
// page, and the app's own where the canvas draws none.

import Words

/// The signed confirmation area's words.
public enum SignedConfirmationWords {
    /// The page's title.
    public static let title: AppWords = "Signed confirmation"

    /// The lead before a key is set up.
    public static let leadBefore: AppWords =
        "Today, when a question needs the stronger confirmation, this app tells Lamplighter that you used Touch ID. A program already running as you on this Mac could say the same. With a key kept in this Mac's security chip, that yes becomes a signature only your finger or your Mac's password can make."
    /// The lead once a key is enrolled.
    public static let leadOn: AppWords =
        "On. A question that needs the stronger confirmation is now signed by this Mac's key, after your Touch ID or your Mac's password."
    /// In place of the page on a source that is not the owner's own service:
    /// the key signs for the owner's service and no other.
    public static let notHere: AppWords =
        "The signed confirmation is set up from your own Lamplighter, not from this copy."

    /// The label over the three steps.
    public static let stepsLabel: AppWords = "Setting it up takes three steps"
    /// The first step.
    public static let makeTitle: AppWords = "This Mac makes a key"
    /// The line under the first step.
    public static let makeDetail: AppWords =
        "It is made inside the Secure Enclave, this Mac's security chip. It cannot be copied or moved off this Mac."
    /// The second step.
    public static let registerTitle: AppWords = "You register it as an administrator"
    /// The line under the second step.
    public static let registerDetail: AppWords =
        "macOS asks for an administrator's password. Lamplighter never sees it. This is what stops another program from registering a key of its own."
    /// The third step.
    public static let tryTitle: AppWords = "You try it once"
    /// The line under the third step.
    public static let tryDetail: AppWords =
        "One Touch ID, to show the key works before anything depends on it."

    /// The mark of a key made.
    public static let made: AppWords = "Made"
    /// The second step's mark while the owner runs the command in Terminal.
    public static let waitingForMacOS: AppWords = "Waiting for macOS"
    /// Over the command that puts the new key into the anchor. A program
    /// could change the copy on its way to Terminal, so the owner checks the
    /// key's id in it against the name the page shows.
    public static let addHow: AppWords =
        "Paste this into Terminal. Before you press Return, check that the file name at its end begins with this key's name above, without the space. Terminal asks for your Mac's password, and your account must be an administrator. Then press Next."
    /// The control that copies a command for Terminal.
    public static let copy: AppWords = "Copy"
    /// The same control for a moment once the command is on the clipboard,
    /// so a press is seen to have done something.
    public static let copied: AppWords = "Copied"
    /// The control of the third step.
    public static let next: AppWords = "Next"
    /// The first step's button.
    public static let setUp: AppWords = "Set up"
    /// In place of the button on a Mac with no security chip.
    public static let cannotMakeKey: AppWords = "This Mac cannot make such a key"
    /// The reason line of the Mac's prompt when the new key is tried.
    public static let tryReason: AppWords = "Try this Mac's new key"

    /// The label over what changes.
    public static let changesLabel: AppWords = "What changes"
    /// What changes: only a signature counts.
    public static let onlySignatureTitle: AppWords = "Only a signature counts on this Mac"
    /// The line under it.
    public static let onlySignatureDetail: AppWords =
        "The terminal chat no longer takes a typed code for these questions. It sends you here or to your phone. Your phone keeps its typed code."
    /// What changes: a new Mac needs a new key.
    public static let newMacTitle: AppWords = "A new Mac needs a new key"
    /// The line under it.
    public static let newMacDetail: AppWords =
        "The key cannot be backed up. A new one is set up the same way, with an administrator's password."
    /// What it does not stop.
    public static let doesNotStopTitle: AppWords = "What it does not stop"
    /// The line under it.
    public static let doesNotStopDetail: AppWords =
        "A program running as you could still replace Lamplighter itself, or change its saved files by hand. The signature protects your yes, not the whole Mac."

    /// The label over the keys once one is enrolled.
    public static let keysLabel: AppWords = "This Mac's key"
    /// The word before a key's short name.
    public static let key: AppWords = "Key"
    /// The mark of a key this Mac holds.
    public static let inUse: AppWords = "In use"
    /// The mark of an enrolled key this Mac does not hold, so the owner sees
    /// a key they did not set up here.
    public static let notOnThisMac: AppWords = "Not on this Mac"
    /// A key that has signed no question yet.
    public static let notUsedYet: AppWords = "Not used for a question yet."
    /// The row of the notice of the last key set up.
    public static let noticeTitle: AppWords = "A notice was saved"
    /// The link to the notices.
    public static let notices: AppWords = "Notices"
    /// Where the notice shows, when no copy went to the phone.
    public static let showsHere: AppWords = "It shows here."
    /// Where the notice shows, when a copy went to the phone.
    public static let showsHereAndOnPhone: AppWords = "It shows here, and on your phone."

    /// The label over replacing and removing.
    public static let ifYouNeedLabel: AppWords = "If you need to"
    /// The row that replaces the key.
    public static let replaceTitle: AppWords = "Replace it"
    /// The line under it.
    public static let replaceDetail: AppWords =
        "After a repair, or on a new Mac. The same three steps."
    /// Its control.
    public static let replace: AppWords = "Set up a new key"
    /// The row that removes the key.
    public static let removeTitle: AppWords = "Remove it"
    /// The line under it.
    public static let removeDetail: AppWords =
        "Takes an administrator's password. Lamplighter then goes back to Touch ID without a key, and says so in a notice."
    /// Its control.
    public static let remove: AppWords = "Remove"
    /// Over the commands that take the keys out of the anchor, once "Remove"
    /// is pressed.
    public static let removeHow: AppWords =
        "Paste this into Terminal. It asks for your Mac's password, and your account must be an administrator. Then press I ran it."
    /// Under the steps when the anchor holds a key that was never tried.
    public static let anchorStranded: AppWords =
        "A key is in the anchor but was never tried, so Lamplighter cannot take a yes that needs a key. Set up a key to go on, or empty the anchor to go back to Touch ID alone."
    /// Over the command that empties the anchor.
    public static let emptyHow: AppWords =
        "To empty it, paste this into Terminal. It asks for your Mac's password, and your account must be an administrator. Then press I ran it."
    /// The control that tells the service the anchor changed.
    public static let ranIt: AppWords = "I ran it"
    /// The label over the limits once a key is enrolled.
    public static let limitsLabel: AppWords = "Its limits"

    /// The key is not in the anchor yet.
    public static let notAnchored: AppWords = "The key is not in the anchor yet."
    /// The service named a key this Mac did not make.
    public static let otherKey: AppWords =
        "Lamplighter named a key this Mac did not make. Nothing was set up."
    /// The Mac could not sign with the new key.
    public static let cannotSign: AppWords = "This Mac cannot sign with the new key."
    /// This Mac holds two keys already.
    public static let twoKeys: AppWords =
        "This Mac holds two keys already. Remove one before setting up another."
    /// A new press after a refusal.
    public static let tryAgain: AppWords = "Try again"
}
