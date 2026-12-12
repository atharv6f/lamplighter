// The two views of text the app did not write: a marked text from outside, or
// from a source this app does not know, is set in the box for outside text;
// a record's string is drawn with its unseen characters in marks; and the
// window's handler throws every address away.

import Core
import Design
import LinkRecords
import SwiftUI
import Testing

@testable import Screens

private typealias BackgroundColour = AttributeScopes.SwiftUIAttributes.BackgroundColorAttribute

@MainActor @Test func onlyTheOwnersTheAgentsAndTheAppsTextsAreDrawnAsTheirOwn() {
    #expect(MarkedTextView.isOwnersOrAgents(.you))
    #expect(MarkedTextView.isOwnersOrAgents(.model))
    #expect(MarkedTextView.isOwnersOrAgents(.harness))
    #expect(!MarkedTextView.isOwnersOrAgents(.outside))
    #expect(!MarkedTextView.isOwnersOrAgents(TextSource(rawValue: "a-source-not-known")))
}

@MainActor @Test func aRecordsUnseenCharacterIsDrawnAsItsNameInAMark() {
    let drawn = RecordTextView.drawn(RecordText("made\u{202E}up").drawnPieces)
    #expect(String(drawn.characters) == "made\u{2009}RIGHT-TO-LEFT OVERRIDE\u{2009}up")
    let marked = drawn.runs.filter { $0.attributes[BackgroundColour.self] == TextMark.fill }
    #expect(marked.count == 1)
    #expect(
        marked.first.map { String(drawn[$0.range].characters) }
            == "\u{2009}RIGHT-TO-LEFT OVERRIDE\u{2009}")
}

@MainActor @Test func aHostsLettersOutsidePlainASCIIAreMarked() {
    let drawn = RecordTextView.drawn(RecordText("p\u{0430}ypal.example", look: .host).drawnPieces)
    #expect(String(drawn.characters) == "p\u{0430}ypal.example")
    let marked = drawn.runs.filter { $0.attributes[BackgroundColour.self] == TextMark.fill }
    #expect(marked.map { String(drawn[$0.range].characters) } == ["\u{0430}"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theWindowsHandlerThrowsEveryAddressAway() async {
    let accepted = await withCheckedContinuation { answered in
        DeadLinks.handler(URL(filePath: "/made-up")) { answered.resume(returning: $0) }
    }
    #expect(!accepted)
}

@MainActor @Test func aMarkedTextInARowIsLedByWhereItCameFromWhenFromOutside() {
    let own = MarkedText(text: "Plan the trip", source: .you, unseen: [], cut: false)
    let outside = MarkedText(text: "Plan the trip", source: .outside, unseen: [], cut: false)
    #expect(
        String(MarkedTextView.rowLine(own, outsideLabel: "From a web page").characters)
            == "Plan the trip")
    #expect(
        String(MarkedTextView.rowLine(outside, outsideLabel: "From a web page").characters)
            == "From a web page: Plan the trip")
}
