// A review's start line: the service's first message without the square
// brackets it writes around it, each unseen character still marked where it
// moved to, and any other message kept as it is.

import Core
import LinkRecords
import Testing

private func harness(_ text: String, unseen: [Unseen] = []) -> MarkedText {
    MarkedText(text: text, source: .harness, unseen: unseen, cut: false)
}

@Test func aReviewsStartIsDrawnWithoutItsBrackets() {
    let start = questionsReviewStart(harness("[Review pull request #42 of made-up-repo.]"))
    #expect(start == harness("Review pull request #42 of made-up-repo."))
}

@Test func anUnseenCharacterInTheStartKeepsItsMarkWhereItMoved() {
    let start = questionsReviewStart(
        harness("[Review made\u{200B}-up]", unseen: [Unseen(start: 12, end: 13, name: "ZWSP")]))
    #expect(start.text == "Review made\u{200B}-up")
    #expect(start.unseen == [Unseen(start: 11, end: 12, name: "ZWSP")])
}

@Test func aStartWithoutBracketsOrNotInTheHarnesssWordsIsKeptAsItIs() {
    let plain = harness("Review pull request #42.")
    #expect(questionsReviewStart(plain) == plain)
    let half = harness("[Review pull request #42.")
    #expect(questionsReviewStart(half) == half)
    let owners = MarkedText(text: "[Review this]", source: .you, unseen: [], cut: false)
    #expect(questionsReviewStart(owners) == owners)
}
