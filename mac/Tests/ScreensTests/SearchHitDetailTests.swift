// A search hit's detail is one text: what is said before the words, and the
// words on one line inside their quotation marks, so it wraps as a whole
// instead of in columns side by side.

import Core
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

private let reply = MarkedText(
    text: "It printed:\n\n```\nhello\n```", source: .model, unseen: [], cut: true)

@MainActor @Test func aChatHitsDetailIsOneTextWithTheQuoteInsideIt() {
    let detail = searchHitDetail(
        before: ChatsInOrderWords.startedOnPhone, found: reply, quoted: true)
    #expect(String(detail.characters) == "Started on your phone. \"It printed: hello\"")
}

@MainActor @Test func aJobsLineStandsWithoutQuotationMarks() {
    let line = MarkedText(text: "Sends the\nmorning news", source: .you, unseen: [], cut: false)
    #expect(
        String(searchHitDetail(before: nil, found: line, quoted: false).characters)
            == "Sends the morning news")
}

@MainActor @Test func wordsFromOutsideAreLedByWhereTheyCameFromBeforeTheQuote() {
    let page = MarkedText(text: "made-up page", source: .outside, unseen: [], cut: false)
    #expect(
        String(searchHitDetail(before: nil, found: page, quoted: true).characters)
            == "From outside: \"made-up page\"")
}
