// A picture of the box a chat draws for a step that read outside text, each
// way it can say more: flagged with hidden characters, as "ChatOutside"
// draws it, read with nothing to say but where it came from, and a
// command's output shown whole. Every word of a record is made up.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

@Test @MainActor func questionsTheBoxOfOutsideText() {
    let page = MarkedText(
        text: "the page tern.example.org/releases", source: .outside, unseen: [], cut: false)
    let folder = MarkedText(text: "notes", source: .model, unseen: [], cut: false)
    let output = MarkedText(
        text: "hello from a made-up command\ndone", source: .outside,
        unseen: [Unseen(start: 28, end: 29, name: "LINE FEED")], cut: false)
    let view = whitePage {
        QuestionsOutsideDrawn(
            note: QuestionsOutsideNote(target: page, flagged: true, unseen: 14),
            seeSpelledOut: {})
        QuestionsOutsideDrawn(
            note: QuestionsOutsideNote(target: page, flagged: false, unseen: nil),
            seeSpelledOut: nil)
        QuestionsOutsideDrawn(
            note: QuestionsOutsideNote(
                target: folder, flagged: false, unseen: 0,
                opening: QuestionsOutsideOpening(of: output)),
            seeSpelledOut: {})
    }
    expectPicture(of: view, width: 640, named: "Outside text", in: "questions")
}
