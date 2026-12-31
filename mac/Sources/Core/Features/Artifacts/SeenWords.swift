// Words a page wrote, made fit for a place of the app's own.

import Foundation

/// Words a page wrote, made fit for a place of the app's own.
public enum SeenWords {
    /// As much as is read before it is sent.
    static let most = 500

    /// The words on one line, with nothing in them that can't be seen: a page
    /// could hide an order to the model in letters nobody sees.
    static func shown(_ text: String, most: Int = SeenWords.most) -> String {
        // One letter can carry thousands of accents, so those are counted too.
        let few = text.unicodeScalars.lazy.filter(isSeen).prefix(most * 4)
        let seen = String(String.UnicodeScalarView(few))
        let line = seen.split(whereSeparator: \.isWhitespace).joined(separator: " ")
        return String(line.prefix(most))
    }

    /// Code as its reader sees it, for the clipboard: lines and spaces stay, and
    /// a letter nobody sees goes, since the code may be pasted where it runs.
    public static func code(_ text: String) -> String {
        let letters = Array(text.unicodeScalars)
        let seen = letters.indices.filter {
            isSeen(letters[$0]) || isPartOfEmoji($0, in: letters)
        }
        return String(String.UnicodeScalarView(seen.map { letters[$0] }))
    }

    private static func isSeen(_ letter: Unicode.Scalar) -> Bool {
        if letter.properties.isWhitespace { return true }
        // An emoji's look and one of its halves are put together with these.
        guard !letter.properties.isDefaultIgnorableCodePoint else { return false }
        return switch letter.properties.generalCategory {
        case .control, .format, .privateUse, .surrogate, .unassigned: false
        default: true
        }
    }
}
