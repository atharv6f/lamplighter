// Pictures of a step opened under its line in a chat: a command with a long
// result, a draft, an edit, a page from outside with hidden characters left
// out, and the sites a search found. Every word is made up.

import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Core
@testable import Screens

private func words(_ text: String, _ source: TextSource = .harness) -> MarkedText {
    MarkedText(text: text, source: source, unseen: [], cut: false)
}

@MainActor private func opened(
    given: [OpenedArgument] = [], edit: [DiffLine] = [], result: StepText? = nil,
    sites: [FoundSite] = []
) -> some View {
    OpenedStepContent(
        opened: OpenedStep(
            given: given, edit: edit, result: result, sites: sites, failed: false,
            took: "Took 0.4 s"), files: noImages
    ) { _ in
        nil
    } openRecord: {
    }
}

@Test @MainActor func aCommandOpened() {
    let commits = (1...20).map { "4f1c2a\($0)  Made-up commit \($0)" }
    let view = whitePage {
        opened(
            result: StepText(exact: words(commits.joined(separator: "\n"))))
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
            })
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
            edit: lines.map { DiffLine(kind: $0.0, pieces: [.shown($0.1)]) })
    }
    expectPicture(of: view, named: "StepEdit", in: "blocks")
}

@Test @MainActor func aPageFromOutsideOpened() {
    let page = MarkedText(
        text:
            "## Release 4\u{200B}\u{200B}\n\n**Saved filters** are on for everyone. The old export format is gone. Files exported before October [still open](https://larkspur.example.org/old).\n\n- Notes for maintainers",
        source: .outside, unseen: [Unseen(start: 12, end: 14, name: "ZERO WIDTH SPACE")],
        cut: false)
    let view = whitePage {
        opened(result: StepText(page: page))
    }
    expectPicture(of: view, named: "StepPage", in: "blocks")
}

@Test @MainActor func aSearchOfTheWebOpened() throws {
    let found = [
        ("Winter ferry times, from 1 December", "https://ferries.example.org/winter"),
        (
            "How to reach the island with a bike, by boat or over the long bridge",
            "https://island.example.org/bike"
        ),
        ("Harbour works", "https://harbour.example.org/works"),
    ]
    let sites = try found.map {
        FoundSite(title: RecordText($0.0), address: try #require(checkedWebAddress($0.1)))
    }
    let view = whitePage {
        opened(sites: sites)
    }
    expectPicture(of: view, named: "StepWebSearch", in: "blocks")
}
