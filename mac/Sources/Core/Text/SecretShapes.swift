// Whether a text looks as if it holds a secret, by its shape alone: a private
// key, a known maker's token, "password: ...", a long random run, or a card's
// number. The service has the same rules for what it may remember
// (core/secret_shapes.py), and leans the same way: a text wrongly held back
// costs a notification its details, and a missed secret would lie in macOS's
// own list. It is a net and not a wall.

import Foundation

/// Whether any of the shapes is in the text.
func looksLikeASecret(_ text: String) -> Bool {
    if text.contains("-----BEGIN"), text.contains("PRIVATE KEY") { return true }
    return holdsAKnownToken(text) || namesASecret(text) || holdsARandomRun(text)
        || holdsACard(text)
}

private func holdsAKnownToken(_ text: String) -> Bool {
    text.contains(#/sk-ant-[A-Za-z0-9_-]{20,}/#)
        || text.contains(#/gh[pousr]_[A-Za-z0-9]{30,}/#)
        || text.contains(#/(?:AKIA|ASIA)[A-Z2-7]{16}/#)
        || text.contains(#/xox[abprs]-[A-Za-z0-9-]{10,}/#)
        || text.contains(#/(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}/#)
        || text.contains(#/eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}/#)
}

/// A word for a secret, then within three characters `=`, `:` or "is", then
/// four characters or more.
private func namesASecret(_ text: String) -> Bool {
    let named =
        #/\b(?:password|passwd|pwd|passcode|secret|token|api key|apikey|api_key|pin)\b.{0,3}?(?:=|:|\bis\b)\s*\S{4,}/#
    return text.lowercased().contains(named.wordBoundaryKind(.simple))
}

/// A run of letters, digits and the marks of base64 whose characters are as
/// mixed as chance would make them: 4.5 bits a character or more.
private func holdsARandomRun(_ text: String) -> Bool {
    text.matches(of: #/[A-Za-z0-9+\/=_-]{23,}/#).contains { found in
        let size = Double(found.output.count)
        let counts = Dictionary(grouping: found.output, by: { $0 }).values.map(\.count)
        let bits = counts.reduce(0.0) { sum, count in
            sum - Double(count) / size * log2(Double(count) / size)
        }
        return bits >= 4.5
    }
}

/// Groups of digits in a row that make a card's number. A card can stand beside
/// other numbers, such as its expiry, so each stretch of whole groups is tried.
private func holdsACard(_ text: String) -> Bool {
    text.matches(of: #/[0-9]+(?:[ -][0-9]+)*/#).contains { found in
        let groups = found.output.split(whereSeparator: { $0 == " " || $0 == "-" })
        return groups.indices.contains { first in
            var digits: [Int] = []
            for group in groups[first...] {
                digits += group.compactMap(\.wholeNumberValue)
                if digits.count > 19 { return false }
                if digits.count >= 13, passesCardCheck(digits) { return true }
            }
            return false
        }
    }
}

/// The check every card's number passes: from the right, each second digit is
/// doubled and its own digits added, and the sum ends in zero.
private func passesCardCheck(_ digits: [Int]) -> Bool {
    let sum = digits.reversed().enumerated().reduce(0) { sum, each in
        guard each.offset % 2 == 1 else { return sum + each.element }
        return sum + (each.element > 4 ? each.element * 2 - 9 : each.element * 2)
    }
    return sum % 10 == 0
}
