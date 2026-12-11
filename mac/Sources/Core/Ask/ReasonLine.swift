// The one line of reason the Mac's prompt for Touch ID or a signature shows,
// inside a sentence macOS writes around it. Text from the model or from
// outside never reaches it.

import LinkRecords
import Words

/// Builds the prompt's line from `text` when its source is the harness, and
/// from the app's own words for the call otherwise. Line breaks become
/// spaces, unseen characters are spelled out by their names, and the line is
/// cut to its limit with a mark. On the trial copy it begins "Trial copy:".
public func reasonLine(_ text: MarkedText?, otherwise: AppWords, source: LinkRole) -> String {
    let words = text.flatMap { $0.source == .harness ? spelledOut($0) : nil } ?? otherwise.text
    let oneLine = String(
        words.map { $0.unicodeScalars.contains(where: isLineBreak) ? " " : $0 })
    let line = (source == .trial ? "Trial copy: " : "") + oneLine
    guard line.count > Limits.promptReasonCharacters else { return line }
    return String(line.prefix(Limits.promptReasonCharacters - 1)) + "…"
}

private func isLineBreak(_ scalar: Unicode.Scalar) -> Bool {
    ["\n", "\r", "\u{0B}", "\u{0C}", "\u{85}", "\u{2028}", "\u{2029}"].contains(scalar)
}

/// The text with each range of unseen characters replaced by its name in
/// brackets. Ranges count code points; they are sorted and overlapping ones
/// merged first, and a range past the end is cut to the text.
private func spelledOut(_ text: MarkedText) -> String {
    let scalars = Array(text.text.unicodeScalars)
    var spelled = ""
    var next = 0
    for range in merged(text.unseen, length: scalars.count) {
        spelled.unicodeScalars.append(contentsOf: scalars[next..<range.start])
        spelled += "[\(range.name)]"
        next = range.end
    }
    spelled.unicodeScalars.append(contentsOf: scalars[next...])
    return spelled
}

private func merged(_ ranges: [Unseen], length: Int) -> [Unseen] {
    let inText = ranges.map {
        Unseen(
            start: max($0.start, 0), end: min(max($0.end, 0), length), name: $0.name)
    }
    .filter { $0.start < $0.end }
    .sorted { $0.start < $1.start }
    var result: [Unseen] = []
    for range in inText {
        if let last = result.last, range.start < last.end {
            result[result.count - 1] = Unseen(
                start: last.start, end: max(last.end, range.end),
                name: "\(last.name), \(range.name)")
        } else {
            result.append(range)
        }
    }
    return result
}
