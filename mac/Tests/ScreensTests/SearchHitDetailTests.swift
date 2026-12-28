// A search hit's second line is one text: what is said of the thing, then the
// words found on one line, with those looked for in bold.

import Core
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

private let reply = MarkedText(
    text: "It printed:\n\n```\nhello\n```", source: .model, unseen: [], cut: true)

private func plain(_ text: AttributedString) -> String { String(text.characters) }

@MainActor @Test func aChatHitsDetailIsWhatIsSaidOfItThenTheWordsOnOneLine() {
    let detail = searchHitDetail(
        about: .words(ChatsInOrderWords.startedOnPhone), found: reply, words: ["hello"])
    #expect(plain(detail) == "Started on your phone. It printed: hello")
    let bold = detail.runs.filter { $0.inlinePresentationIntent == .stronglyEmphasized }
    #expect(bold.map { plain(AttributedString(detail[$0.range])) } == ["hello"])
}

@MainActor @Test func aFactsDetailNamesItsChat() {
    let from = SearchAbout.from(.named(RecordText("Lisbon trip")))
    #expect(
        plain(searchHitDetail(about: from, found: nil, words: ["tram"])) == "From Lisbon trip")
}

@MainActor @Test func wordsFromOutsideAreLedByWhereTheyCameFrom() {
    let page = MarkedText(text: "made-up page", source: .outside, unseen: [], cut: false)
    #expect(
        plain(searchHitDetail(about: nil, found: page, words: ["page"]))
            == "From outside: made-up page")
    #expect(plain(searchHitTitle(.text(page), words: ["page"])) == "From outside: made-up page")
}
