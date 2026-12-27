// The app's own words on a challenge's card: why the stronger confirmation is
// needed, when the challenge runs out, the two controls, and why the
// confirming control does not take a press. The statement's lines are the
// service's, drawn as they came; nothing here replaces them.

import Foundation
import LinkRecords
import Words

/// The words of a challenge's card.
public enum ChallengeWords {
    /// The confirming control. The statement above it says what will happen.
    /// A strong one says it takes Touch ID, as the control that raised the
    /// challenge does, such as "Go back, with Touch ID".
    public static func confirm(_ challenge: Challenge) -> AppWords {
        challenge.level == .strong ? "Confirm, with Touch ID" : "Confirm"
    }
    /// The control that ends the act with nothing sent.
    public static let cancel: AppWords = "Cancel"

    /// Why the stronger confirmation is needed, from the service's reason.
    /// Nil for a challenge whose level is a press, which gives none.
    public static func why(_ challenge: Challenge) -> AppWords? {
        guard challenge.level == .strong else { return nil }
        let needs: AppWords = "so it needs the stronger confirmation."
        switch challenge.why {
        case .cannotUndo?: return "This cannot be undone, " + needs
        case .outsideText?: return "Lamplighter read text from outside before this, " + needs
        case .othersSee?: return "Someone else will see this, " + needs
        case .standingChange?: return "This stays in place after it is done, " + needs
        case .addsPower?: return addsPower + needs
        default: return "This needs the stronger confirmation."
        }
    }

    /// The start of why a change to what Lamplighter may do, from now on,
    /// needs the stronger confirmation. The service gives one reason for a
    /// looser rule, a connector's tool allowed and any version put in use,
    /// which may also take a skill or a power away, so it says "changes".
    static let addsPower: AppWords = "This changes what Lamplighter may do from now on, "

    /// When the challenge runs out, in the zone given.
    public static func runsOut(_ challenge: Challenge, in zone: DrawingZone) -> AppWords {
        "Confirm by " + clockTime(challenge.expiresAt.date, in: zone)
            + ", or nothing is sent."
    }

    /// Why the confirming control takes no press, under it. Nil when the card
    /// says nothing: it takes the press, it waits out its second, or the act
    /// is past its challenge.
    public static func why(_ control: ConfirmingControl) -> AppWords? {
        switch control {
        case .enabled, .notArmed, .notAsking, .ranOut: nil
        case .linesNotWhole: "Read all of it before you confirm."
        case .cannotReadWhole: "The rest could not be read, so this cannot be confirmed in the app."
        case .needsNewerApp: "This needs a newer Lamplighter."
        case .needsThisMacsKey: "This needs this Mac's key, which is set up in Settings."
        case .cannotConfirmHere: "Lamplighter takes no confirmation this app can give."
        }
    }
}
