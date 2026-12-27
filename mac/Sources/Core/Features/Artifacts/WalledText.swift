// The part of the walls round an artifact's page that is plain text: the
// policy put in front of the page, and which addresses the page may open.

import Foundation

/// The text of a page as the app loads it.
public enum WalledText {
    /// The address a page is loaded at. It names no place, so the page belongs
    /// to nobody and may keep nothing, just as at `about:blank`. There, though,
    /// WebKit hides the line and the kind of an error the page's script makes.
    static let address = "data:,"
    /// The same, as WebKit takes it.
    public static let url = URL(string: address)

    /// What the page may load: only what is written inside it. Its own
    /// script and styles run. Nothing comes from an address, and no form is
    /// sent to one. It has no sound or video, also none written inside it: a
    /// playlist can name addresses, and Apple's player asks for those itself.
    static let policy =
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
        + "img-src data:; font-src data:; form-action 'none'; base-uri 'none'"

    /// The page with the policy in front of it.
    ///
    /// A browser holds to a policy from where it stands on, so it comes
    /// before anything the page wrote. The doctype comes before the policy:
    /// without one there, the page would be laid out by the rules for very
    /// old pages. A doctype and a head of the page's own are then skipped.
    public static func page(_ html: String) -> String {
        "<!doctype html><meta charset=\"utf-8\">"
            + "<meta http-equiv=\"Content-Security-Policy\" content=\"\(policy)\">" + html
    }
}

/// The moves a page may make. Every other one is refused, so a page never
/// leaves for an address and never opens another app.
public enum WalledMoves {
    /// Whether the page may open the address in the frame that asks.
    ///
    /// The page itself is loaded at `WalledText.address`, once. After that it
    /// may only jump to a place inside itself: a page that could load its
    /// address again would wipe itself. So would one that loads itself
    /// again after a jump, when its address still ends in the jump. A frame inside
    /// it may be blank or hold text the page wrote, which the page's walls
    /// hold too.
    public static func allows(
        _ address: String, inPageItself: Bool, isItsFirstLoad: Bool, isReload: Bool
    ) -> Bool {
        let (place, jump) = split(address)
        guard inPageItself else { return place == "about:blank" || place == "about:srcdoc" }
        return place == WalledText.address && (isItsFirstLoad || jump && !isReload)
    }

    /// The address up to its `#`, and whether it has one.
    private static func split(_ address: String) -> (place: Substring, jump: Bool) {
        guard let mark = address.firstIndex(of: "#") else { return (address[...], false) }
        return (address[..<mark], true)
    }
}
