// A skill's text as the lines of a code box, and the lines that changed
// between two texts. Each line stays a marked text, with its unseen ranges
// counted from the line's own start, so the view that draws a marked text
// still spells out every character a reader cannot see.

import LinkRecords

/// One line of a code box, and whether it was added, removed or is the same
/// in both texts.
public struct SkillsLine: Sendable, Equatable {
    /// How the line changed.
    public let mark: SkillsLineMark
    /// The line, without its line break.
    public let text: MarkedText
}

/// How a line changed between two texts.
public enum SkillsLineMark: Sendable, Equatable {
    case same, added, removed
}

/// The text cut into its lines, at each line feed, with the carriage return
/// of a carriage return and line feed pair dropped too. The service marks
/// every line end as unseen, as it marks all white space but the plain
/// space, yet a line end is where a line stops, not a character to spell
/// out: so a line end inside an unseen range still cuts, and the range
/// keeps only its part on each line.
func skillsLines(of text: MarkedText) -> [MarkedText] {
    let scalars = Array(text.text.unicodeScalars)
    var lines: [MarkedText] = []
    var start = 0
    for (place, scalar) in scalars.enumerated() where scalar == "\n" {
        let end = place > start && scalars[place - 1] == "\r" ? place - 1 : place
        lines.append(skillsPart(of: text, scalars, from: start, to: end))
        start = place + 1
    }
    lines.append(skillsPart(of: text, scalars, from: start, to: scalars.count))
    return lines
}

/// The code points from `start` to `end`, with the unseen ranges that fall in
/// them moved to count from `start`.
private func skillsPart(
    of text: MarkedText, _ scalars: [Unicode.Scalar], from start: Int, to end: Int
) -> MarkedText {
    var part = String.UnicodeScalarView()
    part.append(contentsOf: scalars[start..<end])
    let unseen = text.unseen.compactMap { range -> Unseen? in
        let from = max(range.start, start)
        let to = min(range.end, end)
        guard from < to else { return nil }
        return Unseen(start: from - start, end: to - start, name: range.name)
    }
    return MarkedText(text: String(part), source: text.source, unseen: unseen, cut: false)
}

/// The first lines of a text, and no more characters than given, or the text
/// itself when it has no more. A start is marked as cut.
func skillsStart(of text: MarkedText, lines: Int, characters: Int) -> MarkedText {
    let scalars = Array(text.text.unicodeScalars)
    let ends = scalars.indices.filter { scalars[$0] == "\n" }
    let end = min(ends.count >= lines ? ends[lines - 1] : scalars.count, characters)
    guard end < scalars.count else { return text }
    let start = skillsPart(of: text, scalars, from: 0, to: end)
    return MarkedText(text: start.text, source: text.source, unseen: start.unseen, cut: true)
}

/// Every line of a text, each marked as added: a skill that is new.
func skillsAddedLines(_ text: MarkedText) -> [SkillsLine] {
    skillsLines(of: text).map { SkillsLine(mark: .added, text: $0) }
}

/// The lines of the second text, with the lines that are not in the first
/// marked added, and the first's lines that are not in the second put in as
/// removed where they were, each before what took its place. Lines are matched by the longest run they share
/// in order, so a line that moved shows as removed and added.
func skillsChangedLines(from before: MarkedText, to after: MarkedText) -> [SkillsLine] {
    let old = skillsLines(of: before)
    let new = skillsLines(of: after)
    // shared[i][j]: how many lines old[i...] and new[j...] share in order.
    var shared = Array(repeating: Array(repeating: 0, count: new.count + 1), count: old.count + 1)
    for i in stride(from: old.count - 1, through: 0, by: -1) {
        for j in stride(from: new.count - 1, through: 0, by: -1) {
            shared[i][j] =
                skillsSameLine(old[i], new[j])
                ? shared[i + 1][j + 1] + 1 : max(shared[i + 1][j], shared[i][j + 1])
        }
    }
    var lines: [SkillsLine] = []
    var i = 0
    var j = 0
    while i < old.count || j < new.count {
        if i < old.count, j < new.count, skillsSameLine(old[i], new[j]) {
            lines.append(SkillsLine(mark: .same, text: new[j]))
            i += 1
            j += 1
        } else if i < old.count, j == new.count || shared[i + 1][j] >= shared[i][j + 1] {
            // A line taken out comes before the line put in its place.
            lines.append(SkillsLine(mark: .removed, text: old[i]))
            i += 1
        } else {
            lines.append(SkillsLine(mark: .added, text: new[j]))
            j += 1
        }
    }
    return lines
}

/// Whether two lines read the same: the same characters, with the same ones
/// hidden. Who wrote them is left out, since a change the agent suggests to
/// the owner's own skill keeps every line it did not touch.
private func skillsSameLine(_ old: MarkedText, _ new: MarkedText) -> Bool {
    old.text == new.text && old.unseen == new.unseen
}
