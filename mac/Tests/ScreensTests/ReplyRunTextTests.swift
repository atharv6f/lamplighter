// A reply's running text as one selectable text: a copy of all of it gives
// the reply's plain text, a list's words start past its marker, a rebuilt
// text is the same text so a selection stays, and VoiceOver still finds its
// headings.

import AppKit
import Core
import Design
import LinkRecords
import Testing

@testable import Screens

private func blocks(_ text: String, unseen: [Unseen] = []) throws -> [TextBlock] {
    try #require(formattedReply(MarkedText(text: text, source: .model, unseen: unseen, cut: false)))
}

private let made =
    "# Made up\nFirst line\nsecond line.\n\n- one\n  - inner\n- two\n\n> said\n\n---\n\nLast `code`."

@MainActor private func runView(
    _ blocks: [TextBlock], roles: ReplyRoles = .chatReply
) -> SelectableTextView {
    let view = SelectableTextView(usingTextLayoutManager: false)
    view.frame = CGRect(x: 0, y: 0, width: 400, height: 400)
    view.setUpAsSelectableText()
    view.textStorage?.setAttributedString(
        ShownText(run: blocks, roles: roles, ground: .day).drawn)
    return view
}

@MainActor @Test func aCopyOfAWholeRunIsTheRepliesPlainText() throws {
    let read = try blocks(made)
    let view = runView(read)
    let storage = try #require(view.textStorage)
    #expect(ShownText.copy(of: storage) == plainText(of: read))
}

@MainActor @Test func aListsWordsStartPastItsMarker() throws {
    let read = try blocks("- one\n- two")
    let drawn = ShownText(run: read, roles: ReplyRoles.chatReply, ground: .day).drawn
    let lines = try #require(
        drawn.attribute(.paragraphStyle, at: 0, effectiveRange: nil) as? NSParagraphStyle)
    #expect(lines.firstLineHeadIndent == 0)
    #expect(lines.headIndent >= Space.cards)
    #expect(lines.tabStops.map(\.location) == [lines.headIndent])
    // Items of a list stand closer together than paragraphs.
    #expect(lines.paragraphSpacing == Space.inControl)
}

@MainActor @Test func aRunRebuiltFromTheSamePiecesIsTheSameText() throws {
    let read = try blocks(
        "a\u{200B}\u{200B}b\nnext",
        unseen: [
            Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE"),
            Unseen(start: 2, end: 3, name: "ZERO WIDTH SPACE"),
        ])
    let once = ShownText(run: read, roles: ReplyRoles.chatReply, ground: .day)
    let again = ShownText(run: read, roles: ReplyRoles.chatReply, ground: .day)
    #expect(once == again)
    #expect(ShownText.copy(of: once.drawn) == "a[ZERO WIDTH SPACE][ZERO WIDTH SPACE]b\nnext")
    let other = ShownText(run: try blocks("a b"), roles: ReplyRoles.chatReply, ground: .day)
    #expect(once != other)
}

@MainActor @Test func aRunWithARuleTakesTheWholeWidth() throws {
    #expect(runView(try blocks("Short.\n\n---\n\nOk.")).size(within: 400).width == 400)
    #expect(runView(try blocks("Short.\n\nOk.")).size(within: 400).width < 400)
}

@MainActor @Test func voiceOverFindsTheRunsHeadings() throws {
    let view = runView(try blocks("# One\nWords.\n\n## Two\nMore."))
    #expect(view.headingRanges.count == 2)
    let rotors = view.accessibilityCustomRotors()
    #expect(rotors.contains { $0.type == .heading })
}

@MainActor @Test func aThoughtStandsOnWholeLines() throws {
    let text = "# One\nWords.\n\nMore.\n\n- a\n- b\n\n> said\n\n## Two\nLast."
    let view = runView(try blocks(text), roles: .chatThinking)
    // Eight lines of words, and an empty one at each of the four places
    // where blocks part.
    #expect(view.size(within: 400).height == 12 * TextRole.chatStep.lineHeight)
}
