// A question's title: the summary the harness wrote, without the lines that
// repeat an argument. The harness writes one summary for every place that
// asks, the terminal and the phone included, and there it lists each
// argument under its first line as "  name: value". The card's box shows
// every argument whole from the question's own arguments, so in the title
// those lines only say it twice, and in an ended question's one line they
// run on. The harness writes each value escaped to one line, so a value
// cannot start a line of its own and be taken out with them.

import LinkRecords

extension Question {
    /// The summary without the lines that repeat one of its arguments, each
    /// unseen range moved with the characters it marks. A summary that is
    /// not the harness's own words is kept whole, since only the harness's
    /// lines have a known form.
    public var title: MarkedText {
        guard summary.source == .harness else { return summary }
        return withoutLines(of: summary, naming: arguments.map(\.name))
    }
}

extension Question {
    /// What the harness says beside the call and its reason, one line for each: a
    /// tool's own sentence, or what the call's server asks, which the owner's yes is
    /// bound to. Nil when it says nothing more, and for a call this app has a question
    /// of its own for, whose card shows the rest, unless its server asks.
    public var notes: MarkedText? {
        guard !isAboutSeveral, ownHeading == nil || rule == "server_asks" else { return nil }
        let text = title
        guard text.source == .harness else { return text }
        let lines = text.text.split(separator: "\n", omittingEmptySubsequences: false)
        guard let first = lines.firstIndex(where: { $0.contains(" asks for your yes") })
        else { return nil }
        // The card has a row for the account.
        let account = "In \(account?.app ?? ""): "
        let isKept = lines.indices.map { $0 > first && !lines[$0].hasPrefix(account) }
        guard isKept.contains(true) else { return nil }
        var kept: [Bool] = []
        var isAfterLine = false
        for (place, line) in lines.enumerated() {
            // The line's end before it goes with it, but for the first that is kept.
            if place > 0 { kept.append(isKept[place] && isAfterLine) }
            kept += Array(repeating: isKept[place], count: line.unicodeScalars.count)
            isAfterLine = isAfterLine || isKept[place]
        }
        return keeping(kept, of: text)
    }
}

/// The text without each line, after the first, that starts with two spaces
/// and one of these names with a colon and a space: the line and the line's
/// end before it are taken out.
func withoutLines(of text: MarkedText, naming names: [String]) -> MarkedText {
    let scalars = Array(text.text.unicodeScalars)
    let starts = names.map { Array("  \($0): ".unicodeScalars) }
    var kept = Array(repeating: true, count: scalars.count)
    for place in scalars.indices where scalars[place] == "\n" {
        let line = scalars[(place + 1)...].prefix { $0 != "\n" }
        guard starts.contains(where: { line.starts(with: $0) }) else { continue }
        for dropped in place..<(place + 1 + line.count) { kept[dropped] = false }
    }
    return keeping(kept, of: text)
}
