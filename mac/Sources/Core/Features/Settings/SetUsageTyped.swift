// What the owner types into the usage page's limits, read as the values
// `usage.set_caps` takes: dollars and cents as millionths of a dollar, and
// whole numbers. Anything else is refused before it is sent, with why.

import LinkRecords
import Words

/// The usage page's typed values.
public enum SetUsageTyped {
    /// Dollars as typed, "3", "3.5", "$3.00", as millionths of a dollar.
    /// Nil for anything else, or more than a million dollars.
    public static func dollars(_ typed: String) -> Money? {
        var text = Substring(typed.trimmingCharacters(in: .whitespaces))
        if text.first == "$" { text = text.dropFirst() }
        let parts = text.split(separator: ".", maxSplits: 1, omittingEmptySubsequences: false)
        guard let whole = parts.first, isDigits(whole, upTo: 7),
            let dollars = Int(whole), dollars <= 1_000_000
        else { return nil }
        guard parts.count == 2 else { return dollars * 1_000_000 }
        let cents = parts[1]
        guard isDigits(cents, upTo: 2), let value = Int(cents) else { return nil }
        let millionths = cents.count == 1 ? value * 100_000 : value * 10_000
        return dollars * 1_000_000 + millionths
    }

    /// A whole number as typed, from 0 to a million. Nil for anything else.
    public static func count(_ typed: String) -> Int? {
        let text = Substring(typed.trimmingCharacters(in: .whitespaces))
        guard isDigits(text, upTo: 7), let value = Int(text), value <= 1_000_000 else {
            return nil
        }
        return value
    }

    /// One run's limits as typed in the form: steps, minutes, tokens and
    /// dollars. Nil while any of them is not a value.
    public static func runLimits(steps: String, minutes: String, tokens: String, cost: String)
        -> RunLimits?
    {
        guard let steps = count(steps), let minutes = count(minutes),
            let tokens = count(tokens), let cost = dollars(cost)
        else { return nil }
        return RunLimits(steps: steps, seconds: minutes * 60, tokens: tokens, cost: cost)
    }

    /// Whether the text is one to `most` ASCII digits.
    private static func isDigits(_ text: Substring, upTo most: Int) -> Bool {
        !text.isEmpty && text.count <= most && text.allSatisfy { $0.isASCII && $0.isNumber }
    }
}
