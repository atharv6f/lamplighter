// Words a page wrote, made fit for a place of the app's own.

import Foundation

/// Words a page wrote, made fit for a place of the app's own.
enum SeenWords {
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
