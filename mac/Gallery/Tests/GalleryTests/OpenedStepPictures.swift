// Pictures of a step opened under its line in a chat: a command with a long
// result, a draft, an edit, and a page from outside with hidden characters
// left out. Every word is made up.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

private func words(_ text: String, _ source: TextSource = .harness) -> MarkedText {
    MarkedText(text: text, source: source, unseen: [], cut: false)
}

@MainActor private func opened(
    given: [OpenedArgument] = [], edit: [DiffLine] = [], result: MarkedText? = nil, rule: String
) -> some View {
    OpenedStepContent(
        opened: OpenedStep(
            given: given, edit: edit, result: result, failed: false,
            took: "It took under a second.", rule: words(rule))
    ) { _ in
        nil
    } openRecord: {
    }
}

@Test @MainActor func aCommandOpened() {
    let commits = (1...20).map { "4f1c2a\($0)  Made-up commit \($0)" }
    let view = whitePage {
        opened(
            result: words(commits.joined(separator: "\n")),
            rule: "Reading the work folder is allowed by its rule.")
    }
    expectPicture(of: view, named: "StepCommand", in: "blocks")
}

@Test @MainActor func aDraftOpened() {
    let given = [
        ("To", "sam@example.invalid"),
        ("Body", "Hi Sam, would Thursday the 8th at 7 work? I was thinking of the Anchor."),
    ]
    let view = whitePage {
        opened(
            given: given.map {
                OpenedArgument(name: RecordText($0.0), value: words($0.1, .model))
            }, rule: "You allowed drafts in this chat.")
    }
    expectPicture(of: view, named: "StepDraft", in: "blocks")
}

@Test @MainActor func anEditOpened() {
    let lines: [(DiffLineKind, String)] = [
        (.kept, "def parse_date(text):"), (.removed, "    day, month = text.split(\"/\")"),
        (.added, "    first, second = text.split(\"/\")"), (.kept, "    return first"),
    ]
    let view = whitePage {
        opened(
            edit: lines.map { DiffLine(kind: $0.0, pieces: [.shown($0.1)]) },
            rule: "Changes in the work folder are allowed by its rule.")
    }
    expectPicture(of: view, named: "StepEdit", in: "blocks")
}

@Test @MainActor func aPageFromOutsideOpened() {
    let page = MarkedText(
        text: "Release 4.\u{200B}\u{200B} Saved filters are on for everyone.",
        source: .outside, unseen: [Unseen(start: 10, end: 12, name: "ZERO WIDTH SPACE")],
        cut: false)
    let view = whitePage {
        opened(result: page, rule: "Reading the web is allowed by its rule.")
    }
    expectPicture(of: view, named: "StepPage", in: "blocks")
}
