// What a job is told, made short enough to read on a card: its first sentence,
// and for new words only the sentences that go and the ones that come. The card
// keeps the whole text behind a press.

import LinkRecords

/// How long a first sentence may be before it is cut at a word. About three lines
/// of a card.
private let longestLead = 200

/// The first sentence of a job's words. Nil when that is all of them, and for a
/// text with characters a reader can't see: their places are counted in the whole
/// text, which then stands on the card as it is.
func jobBriefLead(_ brief: MarkedText) -> MarkedText? {
    guard brief.unseen.isEmpty, let first = jobSentences(brief.text).first else { return nil }
    let lead = cutAtAWord(String(first.drop { "#-* ".contains($0) }), at: longestLead)
    guard lead != brief.text.trimmed else { return nil }
    return MarkedText(text: lead, source: brief.source, unseen: [], cut: false)
}

/// What new words of a job change: the sentences that go and those that come. Nil
/// where they have none in common, or one has characters a reader can't see.
func jobBriefChange(
    from old: MarkedText, to new: MarkedText
) -> (gone: MarkedText?, added: MarkedText?)? {
    guard old.unseen.isEmpty, new.unseen.isEmpty else { return nil }
    let before = jobSentences(old.text)
    let change = jobSentences(new.text).difference(from: before)
    guard change.removals.count < before.count else { return nil }
    return (joined(change.removals, of: old), joined(change.insertions, of: new))
}

/// The sentences of a text, one after the other, with no empty one. A line ends one
/// too, since a list has no full stops.
private func jobSentences(_ text: String) -> [String] {
    text.split(whereSeparator: \.isNewline).flatMap(sentencesOfLine)
}

private func sentencesOfLine(_ line: Substring) -> [String] {
    var sentences: [String] = []
    var start = line.startIndex
    for index in line.indices where ".?!".contains(line[index]) {
        let next = line.index(after: index)
        // A stop inside a word, as in an address, ends nothing, and nor does one
        // after a short form such as "e.g.", which leaves too little before it.
        guard next < line.endIndex, line[next].isWhitespace,
            line.distance(from: start, to: next) > 12
        else { continue }
        sentences.append(String(line[start..<next]).trimmed)
        start = next
    }
    sentences.append(String(line[start...]).trimmed)
    return sentences.filter { !$0.isEmpty }
}

private func joined(
    _ changes: [CollectionDifference<String>.Change], of text: MarkedText
) -> MarkedText? {
    let sentences = changes.map { change in
        switch change {
        case .insert(_, let sentence, _), .remove(_, let sentence, _): sentence
        }
    }
    guard !sentences.isEmpty else { return nil }
    return MarkedText(
        text: sentences.joined(separator: "\n"), source: text.source, unseen: [], cut: false)
}

/// The text, or its start up to the last whole word before `length`.
private func cutAtAWord(_ text: String, at length: Int) -> String {
    guard text.count > length else { return text }
    let start = text.prefix(length)
    let word = start.lastIndex(where: \.isWhitespace) ?? start.endIndex
    return String(start[..<word]).trimmed + "…"
}

extension String {
    /// The text without the spaces and line ends around it.
    fileprivate var trimmed: String {
        let start = drop(while: \.isWhitespace)
        guard let last = start.lastIndex(where: { !$0.isWhitespace }) else { return "" }
        return String(start[...last])
    }
}
