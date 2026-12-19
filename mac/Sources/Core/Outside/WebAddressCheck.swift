// The check a reply's link passes before the owner is offered to open it.
// The address is the model's words, so the app's own code cuts it into its
// parts and allows one plain shape: a web address the owner can read in full
// and that a browser reads the same way. Anything else stays words.

import Ports

/// Gives the address as a `WebAddress` when every part passes, and nil when
/// any part fails: the reply then shows the link's address as text, and
/// nothing can be pressed.
///
/// The parts: at most 2,000 characters, each printable ASCII other than a
/// backslash, so no space, no unseen character and no letter that only looks
/// like another can hide in it; the scheme is exactly `https` or `http`; the
/// place before the path holds no user name, which would come before an `@`,
/// and is a host of ASCII letters, digits, `-` and `.`, with a port of 1 to
/// 65,535 if it names one.
public func checkedWebAddress(_ text: String) -> WebAddress? {
    guard text.unicodeScalars.count <= 2_000,
        text.unicodeScalars.allSatisfy(isAllowedInAddress),
        let rest = afterScheme(text)
    else { return nil }
    let place = rest.prefix { !"/?#".contains($0) }
    guard let host = hostOf(place) else { return nil }
    return WebAddress(text: text, host: host)
}

/// The text after `https://` or `http://`, or nil without either.
private func afterScheme(_ text: String) -> Substring? {
    for scheme in ["https://", "http://"] where text.hasPrefix(scheme) {
        return text.dropFirst(scheme.count)
    }
    return nil
}

/// The host of `<host>` or `<host>:<port>`, or nil for any other place.
private func hostOf(_ place: Substring) -> String? {
    let parts = place.split(separator: ":", omittingEmptySubsequences: false)
    guard (1...2).contains(parts.count), let host = parts.first, isHost(host) else { return nil }
    if parts.count == 2 {
        let digits = parts[1]
        guard (1...5).contains(digits.count), digits.unicodeScalars.allSatisfy(isASCIIDigit),
            let port = Int(digits), (1...65_535).contains(port)
        else { return nil }
    }
    return String(host)
}

/// Letters, digits, `-` and `.`, with a letter or digit at each end.
private func isHost(_ host: Substring) -> Bool {
    guard let first = host.unicodeScalars.first, let last = host.unicodeScalars.last,
        isLetterOrDigit(first), isLetterOrDigit(last)
    else { return false }
    return host.unicodeScalars.allSatisfy { isLetterOrDigit($0) || $0 == "-" || $0 == "." }
}

private func isLetterOrDigit(_ scalar: Unicode.Scalar) -> Bool {
    isASCIIDigit(scalar) || ("a"..."z").contains(scalar) || ("A"..."Z").contains(scalar)
}

private func isASCIIDigit(_ scalar: Unicode.Scalar) -> Bool {
    ("0"..."9").contains(scalar)
}

/// Printable ASCII, from `!` to `~`, other than a backslash, which a browser
/// reads as a slash.
private func isAllowedInAddress(_ scalar: Unicode.Scalar) -> Bool {
    ("!"..."~").contains(scalar) && scalar != "\\"
}

/// Opens a reply's web address in the owner's browser, the address checked
/// again at the press, so only an address that passes ever reaches the
/// opener.
public struct WebPageOpener: Sendable {
    private let opener: any Opener

    /// Opens through the app's opener.
    public init(_ opener: any Opener) {
        self.opener = opener
    }

    /// Hands the address to the opener when it passes the check. Says
    /// whether the browser was given it.
    public func open(_ address: String) async -> Bool {
        guard let checked = checkedWebAddress(address) else { return false }
        return await opener.openWebPage(checked) == .opened
    }
}
