// The app's own words on a challenge's card: its two controls, and why the
// confirming one does not take a press. The statement's lines are the
// service's, drawn as they came; nothing here replaces them.

import LinkRecords
import Words

/// The words of a challenge's card.
public enum ChallengeWords {
    /// The confirming control. The statement above it says what will happen, and
    /// macOS asks the owner to authenticate after the press where that is needed.
    public static let confirm: AppWords = "Confirm"
    /// The control that ends the act with nothing sent.
    public static let cancel: AppWords = "Cancel"

    /// Why the confirming control takes no press, under it. Nil when the card
    /// says nothing: it takes the press, it waits out its second, or the act
    /// is past its challenge.
    public static func why(_ control: ConfirmingControl) -> AppWords? {
        switch control {
        case .enabled, .notArmed, .notAsking, .ranOut: nil
        case .linesNotWhole: "Scroll to the end first."
        case .cannotReadWhole: "Some of it couldn't be read, so it can't be confirmed here."
        case .needsNewerApp: "This needs a newer Lamplighter."
        case .needsThisMacsKey: "This needs this Mac's key, which is set up in Settings."
        case .cannotConfirmHere: "This can't be confirmed in the app."
        }
    }
}
