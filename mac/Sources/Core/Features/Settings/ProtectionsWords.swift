// The words of "How Lamplighter protects you", which are the whole page, and
// of the page under it that lists what the protections don't stop.

import Words

/// One part of "How Lamplighter protects you".
public struct ProtectionsPart: Sendable {
    /// What it is about.
    public let title: AppWords
    /// What holds.
    public let text: AppWords
}

/// The words of "How Lamplighter protects you".
public enum ProtectionsWords {
    /// The page's title.
    public static let title: AppWords = "How Lamplighter protects you"
    /// Its parts, in order. Each is a promise the service's code keeps, so
    /// one changes only with the code that keeps it.
    public static let parts: [ProtectionsPart] = [
        ProtectionsPart(
            title: "What leaves this Mac",
            text:
                "What you ask, and what it reads to answer you, goes to the model you picked. "
                + "With a model on this Mac, it stays here. What that model read and wrote isn't "
                + "given to a paid one until you say so."),
        ProtectionsPart(
            title: "What waits for you",
            text:
                "Sending, posting, and deleting for good. A fixed list in Lamplighter's code "
                + "decides this, and the model can't change it."),
        ProtectionsPart(
            title: "Its own settings",
            text:
                "It can change a setting when you ask. What lets it do more waits until you "
                + "confirm it. It can't change its own code, or sign in for you."),
        ProtectionsPart(
            title: "What it reads from others",
            text:
                "An email or a web page is information. It's never treated as you asking."),
        ProtectionsPart(
            title: "Passwords",
            text:
                "Keys are in your Mac's keychain. Lamplighter never types a password, and "
                + "never pays."),
    ]
}

/// The words of "What this doesn't stop".
public enum LimitsWords {
    /// The page's title, and the link to it.
    public static let title: AppWords = "What this doesn't stop"
}
