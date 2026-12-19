// A marked text with some of its characters taken out, its unseen ranges
// moved with the characters they mark. A page that leaves part of the
// service's words out, such as a question's argument lines, keeps every
// character it still draws marked as the service marked it.

import LinkRecords

/// The text with only the characters whose place is true in `kept`, counted
/// in code points. An unseen range is split where characters were taken out
/// of it, so no kept character is left unmarked. The text is given back as
/// it is when nothing is taken out.
func keeping(_ kept: [Bool], of text: MarkedText) -> MarkedText {
    let scalars = Array(text.text.unicodeScalars)
    guard kept.count == scalars.count, kept.contains(false) else { return text }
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
/// characters that is kept. A range's part past the text's end is dropped,
/// as drawing would cut it.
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
