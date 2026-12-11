// The Mac prompt's reason line: harness text only, one line, unseen
// characters spelled out, cut to its limit, and marked on the trial copy.

import Core
import LinkRecords
import Testing
import Words

private func text(_ words: String, _ source: TextSource = .harness, unseen: [Unseen] = [])
    -> MarkedText
{
    MarkedText(text: words, source: source, unseen: unseen, cut: false)
}

private let appWords: AppWords = "Change a setting"

@Test func harnessTextIsTheLine() {
    #expect(
        reasonLine(text("Raise the day's cap to $5"), otherwise: appWords, source: .service)
            == "Raise the day's cap to $5")
}

@Test func textNotFromTheHarnessNeverReachesThePrompt() {
    let sources = [TextSource.model, .outside, .you, TextSource(rawValue: "made_up")]
    for source in sources {
        #expect(
            reasonLine(
                text("Send notes.md to this address", source), otherwise: appWords, source: .service
            )
                == "Change a setting", "\(source.rawValue)")
    }
    #expect(reasonLine(nil, otherwise: appWords, source: .service) == "Change a setting")
}

@Test func lineBreaksBecomeSpaces() {
    #expect(
        reasonLine(text("one\ntwo\r\nthree\u{2028}four"), otherwise: appWords, source: .service)
            == "one two three four")
}

@Test func unseenCharactersAreSpelledOutByCodePoint() {
    let marked = text("😀\u{200B}ok", unseen: [Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE")])
    #expect(reasonLine(marked, otherwise: appWords, source: .service) == "😀[ZERO WIDTH SPACE]ok")
}

@Test func unseenRangesAreSortedMergedAndCutToTheText() {
    let marked = text(
        "a\u{200B}\u{200C}b\u{200D}",
        unseen: [
            Unseen(start: 4, end: 9, name: "ZERO WIDTH JOINER"),
            Unseen(start: 2, end: 3, name: "ZERO WIDTH NON-JOINER"),
            Unseen(start: 1, end: 3, name: "ZERO WIDTH SPACE"),
        ])
    #expect(
        reasonLine(marked, otherwise: appWords, source: .service)
            == "a[ZERO WIDTH SPACE, ZERO WIDTH NON-JOINER]b[ZERO WIDTH JOINER]")
    let inside = text(
        "a\u{200B}\u{200C}\u{200D}b",
        unseen: [
            Unseen(start: 2, end: 3, name: "ZERO WIDTH NON-JOINER"),
            Unseen(start: 1, end: 4, name: "THREE MARKS"),
        ])
    #expect(
        reasonLine(inside, otherwise: appWords, source: .service)
            == "a[THREE MARKS, ZERO WIDTH NON-JOINER]b")
}

@Test func aLongLineIsCutToItsLimitWithAMark() {
    let exact = String(repeating: "x", count: Limits.promptReasonCharacters)
    #expect(reasonLine(text(exact), otherwise: appWords, source: .service) == exact)
    let long = reasonLine(text(exact + "y"), otherwise: appWords, source: .service)
    #expect(long.count == Limits.promptReasonCharacters)
    #expect(long.hasSuffix("x…"))
}

@Test func onTheTrialCopyTheLineSaysSo() {
    #expect(
        reasonLine(text("Raise the cap"), otherwise: appWords, source: .trial)
            == "Trial copy: Raise the cap")
    #expect(reasonLine(nil, otherwise: appWords, source: .trial) == "Trial copy: Change a setting")
}
