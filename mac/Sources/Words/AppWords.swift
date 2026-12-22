// A text the app itself wrote. The design system's text views draw only this
// type, so a string that came over the link cannot reach them: there is no
// way to make an `AppWords` from a `String`.

/// A text the app itself wrote: words from its source, digits of a number, or
/// other `AppWords` joined together.
///
/// It can be made from a string literal, whose type here is `StaticString`, so
/// only text written in the source fits:
///
///     let title: AppWords = "Reconnecting"
///     let spent: AppWords = "$\(dollars).\(AppWords(cents, digits: 2))"
///
/// There is no initializer that takes a `String`.
public struct AppWords: Sendable, Hashable, ExpressibleByStringInterpolation,
    CustomStringConvertible
{
    /// The words, for a view of the design system to draw.
    public let text: String

    private init(text: String) {
        self.text = text
    }

    /// Makes the words of a text written in the source.
    public init(_ words: StaticString) {
        self.init(text: words.description)
    }

    /// Makes the digits of a whole number, with zeros in front up to `digits`.
    /// A negative number starts with a minus sign.
    public init(_ number: Int, digits: Int = 1) {
        let figures = String(number.magnitude)
        let zeros = String(repeating: "0", count: max(0, digits - figures.count))
        self.init(text: (number < 0 ? "-" : "") + zeros + figures)
    }

    /// Makes the words of a string literal. Its type is `StaticString`, so a
    /// `String` does not fit.
    public init(stringLiteral words: StaticString) {
        self.init(words)
    }

    /// Makes the words of a string literal with words or numbers put into it.
    public init(stringInterpolation: Interpolation) {
        self.init(text: stringInterpolation.text)
    }

    /// Joins words, in order, with nothing between them.
    public static func + (left: AppWords, right: AppWords) -> AppWords {
        AppWords(text: left.text + right.text)
    }

    /// Joins a list of words, with the separator between each two.
    public static func joined(_ parts: [AppWords], separator: AppWords = "") -> AppWords {
        AppWords(text: parts.map(\.text).joined(separator: separator.text))
    }

    /// The words with a small first letter, to follow a comma.
    public var withSmallStart: AppWords {
        AppWords(text: text.prefix(1).lowercased() + text.dropFirst())
    }

    /// The words, as `text` gives them.
    public var description: String { text }

    /// What a string literal with `\(...)` in it is made of: its own words, and
    /// only `AppWords` and whole numbers put into it.
    public struct Interpolation: StringInterpolationProtocol {
        fileprivate var text = ""

        /// Starts an empty text.
        public init(literalCapacity: Int, interpolationCount: Int) {
            text.reserveCapacity(literalCapacity)
        }

        /// Adds a piece of the literal itself.
        public mutating func appendLiteral(_ literal: StaticString) {
            text += literal.description
        }

        /// Adds words the app wrote.
        public mutating func appendInterpolation(_ words: AppWords) {
            text += words.text
        }

        /// Adds the digits of a whole number.
        public mutating func appendInterpolation(_ number: Int) {
            text += AppWords(number).text
        }
    }
}
