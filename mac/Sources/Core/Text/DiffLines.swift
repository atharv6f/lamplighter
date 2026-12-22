// A change in the unified form `git diff` writes, line by line: each line
// told apart as added, removed, kept or a head, so every page that shows a
// change draws it in the one diff look.

import LinkRecords

/// One line of a change as drawn: what kind of line it is, and its pieces
/// with the sign at its start taken off.
public struct DiffLine: Sendable, Equatable {
    /// The kind, which gives its sign and its colour.
    public let kind: DiffLineKind
    /// The line, each unseen character spelled out by name.
    public let pieces: [TextPiece]

    /// Makes the line from its kind and its pieces.
    public init(kind: DiffLineKind, pieces: [TextPiece]) {
        self.kind = kind
        self.pieces = pieces
    }
}

/// The kinds of a change's lines.
public enum DiffLineKind: Sendable, Equatable {
    /// A line the change adds.
    case added
    /// A line the change removes.
    case removed
    /// A line around them that stays.
    case kept
    /// A line that heads a file or a part of one, drawn as it is.
    case head
}

/// The lines of a change in the unified form `git diff` writes. A file's
/// head, from its `diff` line to its first `@@`, is drawn as it is, so its
/// `+++` and `---` lines are not read as lines added or removed.
public func diffLines(of change: MarkedText) -> [DiffLine] {
    var inFileHead = false
    return linesOfPieces(of: change).map { line in
        let first = firstCharacters(line)
        if first.hasPrefix("diff ") { inFileHead = true }
        if first.hasPrefix("@@") { inFileHead = false }
        let sign = inFileHead || first.hasPrefix("@@") ? nil : first.first
        let kind: DiffLineKind
        switch sign {
        case "+"?: kind = .added
        case "-"?: kind = .removed
        case " "?: kind = .kept
        default: kind = .head
        }
        return DiffLine(kind: kind, pieces: kind == .head ? line : signTakenOff(line))
    }
}

/// How many lines the change's start or whole has.
public func diffLineCount(of change: MarkedText) -> Int {
    linesOfPieces(of: change).count
}

/// The characters a line starts with, before any unseen piece.
private func firstCharacters(_ line: [TextPiece]) -> String {
    guard case .shown(let characters) = line.first else { return "" }
    return characters
}

/// The line without its first character, the sign.
private func signTakenOff(_ line: [TextPiece]) -> [TextPiece] {
    guard case .shown(let characters) = line.first else { return line }
    let rest = String(characters.dropFirst())
    return (rest.isEmpty ? [] : [.shown(rest)]) + line.dropFirst()
}
