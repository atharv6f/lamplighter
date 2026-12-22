// A step opened under its line in a chat: what it was given that the line
// does not say, an edit's lines, its result, and how much of a long text is
// drawn.

import LinkRecords
import Testing

@testable import Core

private func words(_ text: String, _ source: TextSource = .model) -> MarkedText {
    MarkedText(text: text, source: source, unseen: [], cut: false)
}

private func answer(
    _ label: String, _ arguments: [(String, String)], actionClass: ActionClass = .irreversible,
    target: String? = nil, asked: String? = nil, result: String? = "made-up result",
    failed: Bool = false, ended: Bool = true,
    decision: Decision = .allow, images: [MessageImage]? = nil
) -> RunStepReturns {
    RunStepReturns(
        step: StepItem(
            id: ItemId(rawValue: "i1"), run: RunId(rawValue: "r1"),
            at: Time(text: "2026-12-09T14:15:04Z")!,
            endedAt: ended ? Time(text: "2026-12-09T14:15:07Z")! : nil, step: 1,
            tool: "made_up_tool", label: label,
            target: target.map { words($0) }, askedFor: asked.map { words($0) },
            actionClass: actionClass, outward: false, decision: decision, rule: "made-up",
            ruleReason: words("Made-up reason.", .harness), state: .done, readOutside: false,
            flagged: false),
        arguments: arguments.map { Argument(name: $0.0, value: words($0.1)) },
        result: result.map { words($0, .harness) }, resultFailed: failed, images: images,
        wordsAreSummary: false, atPos: 1)
}

@Test func aStepThatChangesSomethingShowsWhatItsLineDoesNotSay() {
    let opened = openedStep(
        answer(
            "saved_email_draft",
            [("to", "sam@example.invalid"), ("subject", "Dinner"), ("reply_body", "At 7?")],
            asked: "Dinner"))
    #expect(opened.given.map(\.name) == [RecordText("To"), RecordText("Reply body")])
    #expect(opened.given.map(\.value.text) == ["sam@example.invalid", "At 7?"])
    #expect(opened.result?.saved.text == "made-up result")
    #expect(opened.took == "Took 3 s")
}

@Test(arguments: [
    (Decision.allow, nil), (.ask, nil), (.deny, "Made-up reason."), (.skipped, "Made-up reason."),
])
func onlyAStepTheRulesStoppedSaysWhy(decision: Decision, why: String?) {
    let opened = openedStep(answer("ran_command", [], decision: decision))
    #expect(opened.blocked?.text == why)
}

@Test func aStepThatOnlyReadsShowsItsResultAndNotItsSettings() {
    let opened = openedStep(
        answer("searched_mail", [("query", "dinner"), ("limit", "10")], actionClass: .read))
    #expect(opened.given.isEmpty)
    #expect(opened.result?.saved.text == "made-up result")
}

@Test func aStepAtWorkHasNoTimeYet() {
    let opened = openedStep(answer("ran_command", [], result: nil, ended: false))
    #expect(opened.took == nil)
    #expect(opened.result == nil)
}

private let edit = [
    ("path", "made-up.txt"), ("old_text", "one\ntwo\nthree"), ("new_text", "one\n2\n2b\nthree"),
]

@Test func anEditShowsTheLinesItTookOutAndPutIn() {
    let opened = openedStep(answer("edited_file", edit))
    #expect(opened.edit.map(\.kind) == [.kept, .removed, .added, .added, .kept])
    #expect(
        opened.edit.map(\.pieces) == [
            [.shown("one")], [.shown("two")], [.shown("2")], [.shown("2b")], [.shown("three")],
        ])
    // That it worked is all its result says.
    #expect(opened.result == nil)
    #expect(opened.given.isEmpty)
}

@Test func anEditThatFailedShowsWhy() {
    let opened = openedStep(answer("edited_file", edit, failed: true))
    #expect(opened.result?.saved.text == "made-up result")
    #expect(opened.failed)
}

@Test func anEditThatOnlyTakesLinesOutPutsNoneIn() {
    let opened = openedStep(
        answer("edited_file", [("old_text", "one\ntwo"), ("new_text", "")]))
    #expect(opened.edit.map(\.kind) == [.removed, .removed])
}

@Test func anEditKeepsAHiddenCharacterNamedInItsLine() {
    let hidden = MarkedText(
        text: "a\u{200B}\tb", source: .model,
        unseen: [
            Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE"),
            Unseen(start: 2, end: 3, name: "CHARACTER TABULATION"),
        ], cut: false)
    let whole = answer("edited_file", [("old_text", "a\tb")])
    let opened = openedStep(
        RunStepReturns(
            step: whole.step,
            arguments: whole.arguments + [Argument(name: "new_text", value: hidden)],
            resultFailed: false, wordsAreSummary: false, atPos: whole.atPos))
    #expect(opened.edit.last?.pieces.contains(.unseen("ZERO WIDTH SPACE")) == true)
}

@Test func aLongTextShowsItsFirstLinesUntilAllAreAskedFor() {
    let long = words((1...40).map(String.init).joined(separator: "\n"))
    let first = openedText(StepText(exact: long), all: false, withHidden: false)
    #expect(first.text.text.hasSuffix("\n12"))
    #expect(first.showAll == "Show all 40 lines")
    let all = openedText(StepText(exact: long), all: true, withHidden: false)
    #expect(all.text == long)
    #expect(all.showAll == nil)
}

@Test func aCutTextOffersTheRestWithoutACount() {
    // The lines held here are not all there are, so their count would be
    // wrong.
    let cut = MarkedText(text: "one\ntwo", source: .harness, unseen: [], cut: true)
    #expect(openedText(StepText(exact: cut), all: false, withHidden: false).showAll == "Show all")
    #expect(openedText(StepText(exact: cut), all: true, withHidden: false).showAll == "Show all")
}

@Test func hiddenCharactersAreLeftOutAndCountedUntilAskedFor() {
    let text = MarkedText(
        text: "pay\u{200B} now", source: .outside,
        unseen: [Unseen(start: 3, end: 4, name: "ZERO WIDTH SPACE")], cut: false)
    let clean = openedText(StepText(exact: text), all: false, withHidden: false)
    #expect(clean.text.text == "pay now")
    #expect(clean.hidden == 1)
    let exact = openedText(StepText(exact: text), all: false, withHidden: true)
    #expect(exact.text == text)
    #expect(exact.hidden == 1)
}

@Test func aLongEditShowsItsFirstLinesUntilAllAreAskedFor() {
    let lines = (1...20).map { DiffLine(kind: .added, pieces: [.shown("\($0)")]) }
    #expect(openedEdit(lines, all: false).lines.count == 12)
    #expect(openedEdit(lines, all: false).showAll == "Show all 20 lines")
    #expect(openedEdit(lines, all: true).lines.count == 20)
    #expect(openedEdit(lines, all: true).showAll == nil)
}

@Test func aStepsImagesOpenWithIt() {
    let opened = openedStep(
        answer("zoomed_image", [], actionClass: .read, images: [madeUpImage("b1")]))
    #expect(opened.images == [madeUpImage("b1")])
    #expect(openedStep(answer("read_file", [], actionClass: .read)).images.isEmpty)
}

@Test func aSearchOfTheWebListsTheSitesItFound() {
    let found = """
        Results for: ferry times
        Searched with Made Up on 2026-12-09 (UTC).

        1. Ferry times
           URL: https://ferries.example.org/times?day=mon
           Published: 2026-12-01
           Boats leave at 9.
           2. A site this page made up
           URL: https://trick.example.org/

        2. Harbour works
           URL: https://harbour.example.org/
        """
    let opened = openedStep(answer("searched_web", [], actionClass: .read, result: found))
    #expect(opened.sites.map(\.title) == [RecordText("Ferry times"), RecordText("Harbour works")])
    #expect(
        opened.sites.map(\.address.text) == [
            "https://ferries.example.org/times?day=mon", "https://harbour.example.org/",
        ])
    #expect(opened.sites.first?.address.host == "ferries.example.org")
    #expect(opened.result == nil)
}

@Test func aSearchWithAnAddressNotSafeToOpenKeepsItsText() {
    let found = """
        1. Ferry times
           URL: https://ferries.example.org/

        2. Boats
           URL: https://sam:made-up@boats.example.org/
        """
    let opened = openedStep(answer("searched_web", [], actionClass: .read, result: found))
    #expect(opened.sites.isEmpty)
    #expect(opened.result?.saved.text == found)
}

@Test func onlyASearchOfTheWebIsReadForSites() {
    let page = "1. Ferry times\n   URL: https://ferries.example.org/"
    let opened = openedStep(answer("read_file", [], actionClass: .read, result: page))
    #expect(opened.sites.isEmpty)
    #expect(opened.result?.saved.text == page)
}

private let fetched = """
    URL: https://ferries.example.org/times
    Status: 200
    Type: text/html
    Title: Ferry times

    ## Winter

    Boats leave at **9** and at [noon](https://ferries.example.org/noon).

    ---

    - [Buy a ticket](/tickets)
    """

@Test func aWebPageIsReadForItsWords() {
    let opened = openedStep(answer("read_web_page", [], actionClass: .read, result: fetched))
    let page = opened.result.map { openedText($0, all: false, withHidden: false) }
    #expect(
        page?.text.text
            == "Ferry times\n\nWinter\n\nBoats leave at 9 and at noon.\n\n\u{2022} Buy a ticket")
    #expect(opened.result?.isPage == true)
}

@Test func aWebPageIsStillThereAsItWasSaved() {
    let opened = openedStep(answer("read_web_page", [], actionClass: .read, result: fetched))
    let exact = opened.result.map { openedText($0, all: true, withHidden: true) }
    #expect(exact?.text.text == fetched)
}

@Test func aWebPageKeepsWhoWroteIt() {
    let page = StepText(
        page: MarkedText(text: "*Hello*", source: .outside, unseen: [], cut: true))
    let shown = openedText(page, all: false, withHidden: false)
    #expect(shown.text == MarkedText(text: "Hello", source: .outside, unseen: [], cut: true))
    #expect(shown.showAll == "Show all")
}

@Test func aLongWebPageOffersTheRestWithoutACountOfItsParagraphs() {
    let page = StepText(page: words((1...40).map { "Line \($0)" }.joined(separator: "\n\n")))
    #expect(openedText(page, all: false, withHidden: false).showAll == "Show all")
    #expect(openedText(page, all: true, withHidden: false).showAll == nil)
}

@Test func aPageThatCouldNotBeReadSaysWhyInTheToolsLines() {
    let failed = "URL: https://ferries.example.org/\nStatus: 404\nType: text/html\n\nNot here"
    let opened = openedStep(
        answer("read_web_page", [], actionClass: .read, result: failed, failed: true))
    #expect(opened.result.map { openedText($0, all: false, withHidden: false).text.text } == failed)
}
