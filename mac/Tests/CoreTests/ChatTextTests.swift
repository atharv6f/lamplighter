// A chat's own words: ordinary spaces, tabs and emoji stand in them with no
// mark, and every character that can hide or reorder text keeps its mark,
// in a reply, in one being written, in the owner's message and in a name.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

/// A text marked as the service marks it: each of these characters is a
/// range of its own.
private func marked(_ text: String, unseenAt places: [Int], source: TextSource = .model)
    -> MarkedText
{
    MarkedText(
        text: text, source: source,
        unseen: places.map { Unseen(start: $0, end: $0 + 1, name: "MADE UP") }, cut: false)
}

@Test(arguments: [
    "\u{A0}", "\u{2002}", "\u{2003}", "\u{2009}", "\u{200A}", "\u{202F}", "\u{205F}", "\u{3000}",
])
func aSpaceOfAnotherWidthIsAPlainSpaceInAChat(space: String) {
    let shown = asChatText(marked("granite\(space)4.0\(space)h", unseenAt: [7, 11]))
    #expect(shown == marked("granite 4.0 h", unseenAt: []))
}

@Test func aTabInAChatStaysATab() {
    #expect(asChatText(marked("\tbuild", unseenAt: [0])) == marked("\tbuild", unseenAt: []))
}

@Test(arguments: [
    // A heart in color, a family of three, a rainbow flag and a key.
    ("a \u{2764}\u{FE0F}", [3]), ("\u{1F468}\u{200D}\u{1F469}\u{200D}\u{1F466}", [1, 3]),
    ("\u{1F3F3}\u{FE0F}\u{200D}\u{1F308}", [1, 2]), ("1\u{FE0F}\u{20E3}", [1]),
])
func thePartsOfAnEmojiHaveNoMark(text: String, places: [Int]) {
    #expect(asChatText(marked(text, unseenAt: places)) == marked(text, unseenAt: []))
}

@Test(arguments: [
    // No width, a new direction, a lone carriage return, a letter of the tag
    // block, a line separator, and a no-width no-break space.
    "\u{200B}", "\u{202E}", "\r", "\u{E0041}", "\u{2028}", "\u{FEFF}", "\u{2060}",
    // The parts of an emoji where there is no emoji, or one too many.
    "\u{200D}", "\u{FE0F}", "\u{1F44D}\u{FE0F}\u{FE0F}", "\u{1F44D}\u{200D}",
])
func aCharacterThatCanHideTextKeepsItsMarkInAChat(hidden: String) {
    let text = "a\(hidden)b"
    let place = text.unicodeScalars.count - 2
    let shown = asChatText(marked(text, unseenAt: [place]))
    #expect(shown == marked(text, unseenAt: [place]))
}

@Test func aMarkOverMoreThanASpaceStaysOnTheRest() {
    let text = MarkedText(
        text: "a\u{200B}\u{A0}\u{200B}b", source: .model,
        unseen: [
            Unseen(start: 1, end: 4, name: "THREE MARKS"),
            // Outside the text, as a wrong record could say.
            Unseen(start: 9, end: 12, name: "PAST THE END"),
            Unseen(start: 6, end: 2, name: "BACKWARD"),
        ], cut: false)
    #expect(
        pieces(of: asChatText(text)) == [
            .shown("a"), .unseen("THREE MARKS"), .shown(" "), .unseen("THREE MARKS"), .shown("b"),
        ])
}

/// The service's words with a narrow space, as a field of a record.
func narrowWords(_ source: String) -> String {
    #"""
    {"text": "4.0\u202fh", "source": "\#(source)", "cut": false,
     "unseen": [{"start": 3, "end": 4, "name": "NARROW NO-BREAK SPACE"}]}
    """#
}

@MainActor @Test func aReplyTheWordsBeforeAStepAndAMessageHaveNoMarkOnASpace() throws {
    let message = messageJSON("m1", "made-up").replacingOccurrences(
        of: madeUpWords("made-up", source: "you"), with: narrowWords("you"))
    let reply = replyJSON("y1").replacingOccurrences(
        of: madeUpWords("made-up reply", source: "model"), with: narrowWords("model"))
    let step = stepJSON("t1", step: 1, label: "read_file")
    let said = String(step.dropLast()) + #", "said": \#(narrowWords("model"))}"#
    let store = try chatStore(
        session: sessionJSON(), items: [message, said, reply], runs: [runJSON(fields: endedDone)])
    let texts = shownRows(store).compactMap { row -> MarkedText? in
        switch row {
        case .reply(let reply): return reply.text
        case .message(let message):
            guard case .saved(let text) = message.text else { return nil }
            return text
        case .work(let work): return work.groups[0].said
        default: return nil
        }
    }
    let words = marked("4.0 h", unseenAt: [])
    #expect(texts == [marked("4.0 h", unseenAt: [], source: .you), words, words])
}

@MainActor @Test func aReplyBeingWrittenHasNoMarkOnASpace() throws {
    let writing = LiveWriting()
    let session = SessionId(rawValue: "s1")
    func told(_ text: String, _ places: [Int]) -> WritingSignal {
        WritingSignal(
            session: session, run: RunId(rawValue: "r1"), step: 1,
            text: marked(text, unseenAt: places))
    }
    // The first text and a later one are taken in two places.
    writing.apply(told("4.0\u{202F}h", [3]))
    #expect(writing.text(of: session)?.text == marked("4.0 h", unseenAt: []))
    writing.apply(told("4.0\u{202F}h\u{202F}tiny", [3, 5]))
    #expect(writing.text(of: session)?.text == marked("4.0 h tiny", unseenAt: []))
}

@Test func aChatNamedByItsFirstWordsHasNoMarkOnASpace() throws {
    let words = try chatRecord(narrowWords("you")) as Json
    let session = MadeUp.session("s1", with: ["first_words": words])
    #expect(chatName(session) == .firstWords(marked("4.0 h", unseenAt: [], source: .you)))
}

/// A chat whose model has written a text of this many bytes, and a way to go
/// on with it.
@MainActor private func writingLive(_ bytes: Int) throws -> (LiveText, (String) -> Void) {
    let writing = LiveWriting()
    let session = SessionId(rawValue: "s1")
    func tell(_ text: String) {
        writing.apply(
            WritingSignal(
                session: session, run: RunId(rawValue: "r1"), step: 1,
                text: marked(text, unseenAt: [])))
    }
    tell(String(repeating: "a", count: bytes))
    return (try #require(writing.text(of: session)), tell)
}

@MainActor @Test func aLongReplyRestsBetweenDrawingsAndLosesNothing() throws {
    let start = String(repeating: "a", count: Limits.quicklyDrawnBytes + 1)
    let (live, tell) = try writingLive(start.count)
    #expect(live.beginRest())
    tell(start + " one")
    tell(start + " one two")
    #expect(live.text.text == start)
    live.endRest()
    #expect(live.text.text == start + " one two")
    #expect(live.forms.blocks(of: live.text) != nil)
    // Nothing is held any more.
    tell(start + " one two three")
    #expect(live.text.text == start + " one two three")
}

@MainActor @Test func aShortReplyIsShownAtOnceAlsoAfterALongOne() throws {
    let (short, more) = try writingLive(10)
    #expect(!short.beginRest())
    more("the next piece")
    #expect(short.text.text == "the next piece")

    let (long, next) = try writingLive(Limits.quicklyDrawnBytes + 1)
    #expect(long.beginRest())
    next("a new call")
    #expect(long.text.text == "a new call")
    long.endRest()
    #expect(long.text.text == "a new call")
}
