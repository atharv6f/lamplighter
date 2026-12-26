// What the owner types into the usage page's limits, read as the values
// `usage.set_limits` takes: dollars as millionths of a dollar, minutes as
// seconds, and whole numbers. An empty field is no limit. Anything else is
// refused before it is sent, with what the field takes.

import Foundation
import LinkRecords
import Words

/// What a limit's field was read as.
public enum SetUsageTyped: Sendable, Equatable {
    /// Nothing typed.
    case noLimit
    /// A value the limit takes.
    case value(Int)
    /// Anything else.
    case notAValue

    /// The most a limit takes, in the field's own unit: dollars, minutes, or
    /// a count. The service holds the same bounds.
    static func most(_ limit: SetUsageLimit) -> Int {
        limit == .runSeconds ? 10_080 : 10_000
    }

    /// Reads what was typed into a limit's field.
    public init(_ typed: String, for limit: SetUsageLimit) {
        let text = typed.trimmingCharacters(in: .whitespaces)
        guard !text.isEmpty else {
            self = .noLimit
            return
        }
        let value: Int? =
            limit.isMoney
            ? Self.dollars(text) : Self.whole(text).map { limit == .runSeconds ? $0 * 60 : $0 }
        let unit = limit.isMoney ? 1_000_000 : limit == .runSeconds ? 60 : 1
        guard let value, value > 0, value <= Self.most(limit) * unit else {
            self = .notAValue
            return
        }
        self = .value(value)
    }

    /// A limit as its field shows it: "$3.00", "20", "1.5", and nothing for
    /// no limit.
    public static func shown(_ value: Int?, for limit: SetUsageLimit) -> String {
        guard let value else { return "" }
        if limit.isMoney { return moneyWords(value).text }
        guard limit == .runSeconds else { return countWords(value).text }
        // Only the settings file can hold a limit that is no whole minute.
        return value % 60 == 0
            ? countWords(value / 60).text : String(format: "%.1f", Double(value) / 60)
    }

    /// Dollars as typed, "3", "3.5", "$3.00", as millionths of a dollar.
    private static func dollars(_ typed: String) -> Money? {
        let text = typed.hasPrefix("$") ? typed.dropFirst() : Substring(typed)
        let parts = text.split(separator: ".", maxSplits: 1, omittingEmptySubsequences: false)
        guard let first = parts.first, let dollars = whole(String(first)) else { return nil }
        guard parts.count == 2 else { return dollars * 1_000_000 }
        let cents = parts[1]
        guard isDigits(cents, upTo: 2), let value = Int(cents) else { return nil }
        let millionths = cents.count == 1 ? value * 100_000 : value * 10_000
        return dollars * 1_000_000 + millionths
    }

    /// A whole number as typed, with or without the comma the field shows:
    /// "100", "1,000".
    private static func whole(_ typed: String) -> Int? {
        let groups = typed.split(separator: ",", omittingEmptySubsequences: false)
        let grouped = groups.dropFirst().allSatisfy { $0.count == 3 }
        let digits = Substring(groups.joined())
        guard grouped, isDigits(digits, upTo: 7) else { return nil }
        return Int(digits)
    }

    /// Whether the text is one to `most` ASCII digits.
    private static func isDigits(_ text: Substring, upTo most: Int) -> Bool {
        !text.isEmpty && text.count <= most && text.allSatisfy { $0.isASCII && $0.isNumber }
    }
}
