// A question's title: the harness's summary without the lines that repeat
// its arguments, each unseen character still marked where it moved to, and
// any other line, or a summary not in the harness's words, kept whole.

import Core
import LinkRecords
import TestKit
import Testing

/// The summary as the harness writes it for a made-up file write: its first
/// line, then one line for each argument. Each line's end is marked unseen,
/// as the service marks all white space but the plain space.
private let writeSummary =
    "write_file asks for your yes: a change that can be undone. The rule made_up asks for it.\n"
    + "  content: hello\n  path: made-up-note.txt"

private func lineEnds(in text: String) -> [Unseen] {
    text.unicodeScalars.enumerated().filter { $0.element == "\n" }.map {
        Unseen(start: $0.offset, end: $0.offset + 1, name: "LINE FEED")
    }
}

private func question(
    summary: String, unseen: [Unseen]? = nil, source: String = "harness",
    arguments: [String] = ["content", "path"]
) -> Question {
    let marks = (unseen ?? lineEnds(in: summary)).map { mark -> Json in
        .object(["start": .int(mark.start), "end": .int(mark.end), "name": .string(mark.name)])
    }
    let markedArguments = arguments.map { name -> Json in
        .object([
            "name": .string(name),
            "value": .object([
                "text": .string("made-up value"), "source": .string("model"),
                "unseen": .array([]), "cut": .bool(false),
            ]),
        ])
    }
    return MadeUp.question(
        "q1", session: "s1",
        with: [
            "summary": .object([
                "text": .string(summary), "source": .string(source), "unseen": .array(marks),
                "cut": .bool(false),
            ]),
            "arguments": .array(markedArguments),
        ])
}

@Test func theTitleLeavesOutTheLinesThatRepeatTheArguments() {
    let title = question(summary: writeSummary).title
    #expect(
        title.text
            == "write_file asks for your yes: a change that can be undone. The rule made_up asks for it."
    )
    #expect(title.unseen.isEmpty)
    #expect(title.source == .harness)
}

@Test func aLineThatNamesNoArgumentStaysInTheTitle() {
    let summary = "Asked by a helper:\n" + writeSummary + "\n  other: kept"
    let title = question(summary: summary).title
    #expect(
        title.text
            == "Asked by a helper:\nwrite_file asks for your yes: a change that can be undone."
            + " The rule made_up asks for it.\n  other: kept")
    #expect(title.unseen == lineEnds(in: title.text))
}

@Test func anUnseenCharacterKeptInTheTitleStaysMarkedWhereItMoved() {
    // A zero width space in the line after the arguments, at place 5 of it.
    let summary = "Asks.\n  path: a.txt\nkept\u{200B} line"
    let place = summary.unicodeScalars.count - 6
    let title = question(
        summary: summary,
        unseen: lineEnds(in: summary) + [
            Unseen(start: place, end: place + 1, name: "ZERO WIDTH SPACE")
        ],
        arguments: ["path"]
    ).title
    #expect(title.text == "Asks.\nkept\u{200B} line")
    #expect(
        title.unseen == [
            Unseen(start: 5, end: 6, name: "LINE FEED"),
            Unseen(start: 10, end: 11, name: "ZERO WIDTH SPACE"),
        ])
}

@Test func aRangeAcrossALineTakenOutKeepsMarkingWhatIsKept() {
    // One range from the first line's last character to the start of the
    // line after the argument's.
    let summary = "Asks\u{200B}\n  path: a.txt\n\u{200B}next"
    let title = question(
        summary: summary, unseen: [Unseen(start: 4, end: 21, name: "MADE-UP RUN")],
        arguments: ["path"]
    ).title
    #expect(title.text == "Asks\u{200B}\n\u{200B}next")
    #expect(title.unseen == [Unseen(start: 4, end: 7, name: "MADE-UP RUN")])
}

@Test func theFirstLineIsNeverTakenOut() {
    let title = question(summary: "  path: a.txt\n  path: b.txt", arguments: ["path"]).title
    #expect(title.text == "  path: a.txt")
}

@Test func aSummaryNotInTheHarnesssWordsIsKeptWhole() {
    let outside = question(summary: writeSummary, source: "outside")
    #expect(outside.title == outside.summary)
}

@Test func aSummaryWithNoArgumentLinesIsKeptAsItIs() {
    let plain = question(summary: "Read this web page?", arguments: ["url"])
    #expect(plain.title == plain.summary)
}
