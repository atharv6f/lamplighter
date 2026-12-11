// Counts and sizes, written the same way on every screen: "1,204" and
// "3.2 MB".

import Words

/// A whole number with a comma between each three digits: "1,204".
public func countWords(_ number: Int) -> AppWords {
    var groups: [Int] = []
    var rest = number.magnitude
    repeat {
        groups.insert(Int(rest % 1_000), at: 0)
        rest /= 1_000
    } while rest > 0
    let first = AppWords(groups[0])
    let others = groups.dropFirst().map { AppWords($0, digits: 3) }
    let sign: AppWords = number < 0 ? "-" : ""
    return sign + AppWords.joined([first] + others, separator: ",")
}

/// A size in bytes, by thousands as macOS shows sizes: "512 B", "3.2 MB",
/// to one decimal place, rounded half up.
public func sizeWords(bytes: Int) -> AppWords {
    let units: [AppWords] = ["B", "KB", "MB", "GB", "TB"]
    var scale = 1
    var unit = 0
    while unit < units.count - 1, bytes >= scale * 1_000 {
        scale *= 1_000
        unit += 1
    }
    guard unit > 0 else { return "\(countWords(bytes)) B" }
    var tenths = (bytes * 10 + scale / 2) / scale
    // Rounding can carry a size to the next unit: 999,950 bytes is 1.0 MB.
    if tenths >= 10_000, unit < units.count - 1 {
        tenths = (tenths + 500) / 1_000
        unit += 1
    }
    return "\(countWords(tenths / 10)).\(tenths % 10) " + units[unit]
}
