// The formatted forms of a reply while the model writes it. The service sends
// the whole text again with every piece, and reading all of it each time took
// longer the longer the reply got. So the text is cut where what comes after
// can no longer change what stands before: each stretch before a cut is read
// once and kept, and only the last one is read again.

import LinkRecords

/// The forms of a text that grows at its end.
public struct GrowingForms: Sendable {
    /// The stretches that no longer change, oldest first.
    public private(set) var settled: [SettledStretch] = []
    /// The blocks after them, which the next piece may change.
    public private(set) var tail: [TextBlock] = []
    /// The text the blocks were read from. Nil until one is taken, and while
    /// the last one is to be drawn plain.
    private var text: MarkedText?
    /// Where in the text the settled stretches end.
    private var end = TextPlace()

    /// Holds no text yet.
    public init() {}

    /// The blocks of this text, or nil when it is not the one held.
    public func blocks(of text: MarkedText) -> [TextBlock]? {
        guard text == self.text else { return nil }
        return settled.flatMap(\.blocks) + tail
    }

    /// Whether the text last taken is drawn in its forms: it is the model's,
    /// and not longer than the limit.
    public var isFormatted: Bool { text != nil }

    /// Takes the text as it is now. One that does not go on from the text
    /// before is read from its start.
    public mutating func take(_ new: MarkedText) {
        guard new.source == .model else { return self = GrowingForms() }
        if !goesOn(in: new) { self = GrowingForms() }
        let rest = part(of: new, after: end)
        guard end.characters + rest.text.unicodeScalars.count <= Limits.formattedCharacters else {
            return self = GrowingForms()
        }
        let steps = ParserSteps()
        let read = growingBlocks(of: units(of: rest, steps: steps), steps: steps)
        text = new
        guard let cut = place(ofLine: read.settled.lines, in: rest) else {
            tail = read.blocks
            return
        }
        settled.append(
            SettledStretch(id: settled.count, blocks: Array(read.blocks[..<read.settled.blocks])))
        tail = Array(read.blocks[read.settled.blocks...])
        end = TextPlace(bytes: end.bytes + cut.bytes, characters: end.characters + cut.characters)
    }

    /// Whether the settled stretches are still the start of the text.
    private func goesOn(in new: MarkedText) -> Bool {
        guard let text else { return false }
        return new.text.utf8.count >= end.bytes
            && text.text.utf8.prefix(end.bytes).elementsEqual(new.text.utf8.prefix(end.bytes))
            && marks(of: text, before: end) == marks(of: new, before: end)
    }
}

/// A stretch of a growing text that no longer changes.
public struct SettledStretch: Sendable, Equatable, Identifiable {
    /// Its number, from 0.
    public let id: Int
    /// Its blocks.
    public let blocks: [TextBlock]
}

/// A place in a text, counted as Swift finds it fast, and as the service
/// counts it.
private struct TextPlace {
    var bytes = 0
    var characters = 0
}

private func marks(of text: MarkedText, before place: TextPlace) -> [Unseen] {
    text.unseen.filter { $0.start < place.characters }
}

/// The text after a place, its marks counted from there.
private func part(of text: MarkedText, after place: TextPlace) -> MarkedText {
    guard place.bytes > 0 else { return text }
    let start = text.text.utf8.index(text.text.startIndex, offsetBy: place.bytes)
    return MarkedText(
        text: String(text.text[start...]), source: text.source,
        unseen: text.unseen.filter { $0.start >= place.characters }.map {
            Unseen(
                start: $0.start - place.characters, end: $0.end - place.characters, name: $0.name)
        }, cut: text.cut, whole: text.whole)
}

/// Where a line of the text starts, or nil for the first one, and where a mark
/// lies across its start: a mark is read whole.
private func place(ofLine line: Int, in text: MarkedText) -> TextPlace? {
    guard line > 0 else { return nil }
    var place = TextPlace()
    var ends = 0
    for scalar in text.text.unicodeScalars {
        place.bytes += UTF8.width(scalar)
        place.characters += 1
        if scalar == "\n" { ends += 1 }
        if ends == line { break }
    }
    let isMarkedAcross = text.unseen.contains {
        $0.start < place.characters && place.characters < $0.end
    }
    return isMarkedAcross ? nil : place
}
