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
    guard kept.contains(false) else { return text }
    var newPlaces: [Int] = []
    var count = 0
    for place in kept.indices {
        newPlaces.append(count)
        if kept[place] { count += 1 }
    }
    let keptScalars = scalars.indices.filter { kept[$0] }.map { scalars[$0] }
    return MarkedText(
        text: String(String.UnicodeScalarView(keptScalars)), source: text.source,
        unseen: text.unseen.flatMap { moved($0, keeping: kept, to: newPlaces) },
        cut: text.cut, whole: text.whole)
}

/// An unseen range in the text's new places: one range for each run of its
/// characters that is kept, so a kept character is never left unmarked. A
/// range's part past the text's end is dropped, as drawing would cut it.
private func moved(_ range: Unseen, keeping kept: [Bool], to newPlaces: [Int]) -> [Unseen] {
    let start = max(range.start, 0)
    let end = min(range.end, kept.count)
    guard start < end else { return [] }
    var result: [Unseen] = []
    for place in start..<end where kept[place] {
        let newPlace = newPlaces[place]
        if let last = result.last, last.end == newPlace {
            result[result.count - 1] = Unseen(
                start: last.start, end: newPlace + 1, name: range.name)
        } else {
            result.append(Unseen(start: newPlace, end: newPlace + 1, name: range.name))
        }
    }
    return result
}
