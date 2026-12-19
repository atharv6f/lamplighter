// The line over a box of outside text: it says the text came from outside
// whoever wrote what follows the label.

import LinkRecords
import Testing

@testable import Screens

@MainActor @Test func theLineOverABoxOfOutsideTextAlwaysLeadsWithItsLabel() {
    func line(_ text: MarkedText?) -> String {
        String(MarkedTextView.ledLine(text, label: "From outside").characters)
    }
    let folder = MarkedText(text: "made-up-folder", source: .model, unseen: [], cut: false)
    let page = MarkedText(text: "made-up.example", source: .outside, unseen: [], cut: false)
    let empty = MarkedText(text: "", source: .model, unseen: [], cut: false)
    #expect(line(folder) == "From outside: made-up-folder")
    #expect(line(page) == "From outside: made-up.example")
    #expect(line(empty) == "From outside")
    #expect(line(nil) == "From outside")
}
