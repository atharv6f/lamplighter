// A picture of the box a chat draws for a step that read outside text, each
// way it can say more: flagged with hidden characters, as "ChatOutside"
// draws it, and read with nothing to say but where it came from. Every word
// of a record is made up.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@Test @MainActor func questionsTheBoxOfOutsideText() {
    let page = MarkedText(
        text: "the page tern.example.org/releases", source: .outside, unseen: [], cut: false)
    let view = whitePage {
        QuestionsOutsideDrawn(
            note: QuestionsOutsideNote(target: page, flagged: true, unseen: 14),
            seeSpelledOut: {})
        QuestionsOutsideDrawn(
            note: QuestionsOutsideNote(target: page, flagged: false, unseen: nil),
            seeSpelledOut: nil)
    }
    expectPicture(of: view, width: 640, named: "Outside text", in: "questions")
}
