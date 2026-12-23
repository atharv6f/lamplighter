// A chat's own words, with the marks of harmless characters taken off. The
// service marks every character a reader could miss, which is right for a
// question, a command or a change the owner is asked to judge. In what the
// model and the owner write to each other, most of those are ordinary: a
// narrow space in a name, a tab in code, the parts of an emoji.

import LinkRecords

/// The text as a chat shows it. Each other kind of space becomes a plain
/// space, so what is copied is what is seen, and a tab and the parts of an
/// emoji are kept with no mark. Every character that can hide or reorder
/// text keeps its mark. No code point is added or taken out, so places
/// counted in the text still hold.
func asChatText(_ text: MarkedText) -> MarkedText {
    guard !text.unseen.isEmpty else { return text }
    let scalars = Array(text.text.unicodeScalars)
    var shown = String.UnicodeScalarView()
    shown.append(contentsOf: scalars.map { isSpace($0) ? " " : $0 })
    return MarkedText(
        text: String(shown), source: text.source,
        unseen: text.unseen.flatMap { withoutHarmless($0, in: scalars) },
        cut: text.cut, whole: text.whole)
}

/// The parts of the range that keep its mark.
private func withoutHarmless(_ range: Unseen, in scalars: [Unicode.Scalar]) -> [Unseen] {
    var kept: [Unseen] = []
    var start = range.start
    for place in scalars.indices.clamped(to: range.start..<max(range.start, range.end))
    where isHarmless(place, in: scalars) {
        if start < place { kept.append(Unseen(start: start, end: place, name: range.name)) }
        start = place + 1
    }
    if start < range.end { kept.append(Unseen(start: start, end: range.end, name: range.name)) }
    return kept
}

private func isHarmless(_ place: Int, in scalars: [Unicode.Scalar]) -> Bool {
    let scalar = scalars[place]
    return isSpace(scalar) || scalar == "\t" || isPartOfEmoji(place, in: scalars)
}

/// Whether the character is a space with a width: a plain, no-break, narrow
/// or wide one. Those with no width are format characters, not spaces.
private func isSpace(_ scalar: Unicode.Scalar) -> Bool {
    scalar.properties.generalCategory == .spaceSeparator
}

/// Whether the character only says how the emoji before it is drawn, or
/// joins it to the emoji after it. Anywhere else the same characters are
/// unseen, and a row of them can carry a hidden message.
private func isPartOfEmoji(_ place: Int, in scalars: [Unicode.Scalar]) -> Bool {
    guard place > 0 else { return false }
    let before = scalars[place - 1]
    switch scalars[place] {
    case "\u{FE0E}", "\u{FE0F}":
        return before.properties.isEmoji
    case "\u{200D}":
        return (before.properties.isEmoji || before == "\u{FE0F}")
            && place + 1 < scalars.count && scalars[place + 1].properties.isEmoji
    default:
        return false
    }
}
