// How the line of what needs the owner is cut into pieces to wrap: between
// words, never between a place and the stop or comma straight after it.

import Testing

@testable import Design

@MainActor private func cut(_ parts: [LinePart]) -> [String] {
    NeedsYouLine.pieces(of: parts).map { piece in
        let shown = piece.open == nil ? piece.text : "[\(piece.text)]"
        return piece.spaceAfter ? shown + " " : shown
    }
}

@MainActor @Test func wordsAreCutAtTheirSpaces() {
    #expect(cut([.words("Two things need you.")]) == ["Two ", "things ", "need ", "you."])
}

@MainActor @Test func aPlaceKeepsTheCommaAfterIt() {
    let parts: [LinePart] = [
        .words("Six in "), .place("Activity", open: {}), .words(", and one in "),
        .place("Memory", open: {}), .words("."),
    ]
    #expect(
        cut(parts) == ["Six ", "in ", "[Activity]", ", ", "and ", "one ", "in ", "[Memory]", "."])
}

@MainActor @Test func aSpaceAfterAPlaceStaysWithThePlace() {
    let parts: [LinePart] = [.place("Memory", open: {}), .words(" and "), .place("Jobs", open: {})]
    #expect(cut(parts) == ["[Memory] ", "and ", "[Jobs]"])
}
