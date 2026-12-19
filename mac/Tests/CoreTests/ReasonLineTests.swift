// The Mac prompt's reason line: harness text only, one line, unseen
// characters spelled out, reading on from macOS's "is trying to", cut to its
// limit, and marked on the trial copy.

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
            == "raise the day's cap to $5")
}

@Test func textNotFromTheHarnessNeverReachesThePrompt() {
    let sources = [TextSource.model, .outside, .you, TextSource(rawValue: "made_up")]
    for source in sources {
        #expect(
            reasonLine(
                text("Send notes.md to this address", source), otherwise: appWords, source: .service
            )
                == "change a setting", "\(source.rawValue)")
    }
    #expect(reasonLine(nil, otherwise: appWords, source: .service) == "change a setting")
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

@Test func onTheTrialCopyTheLineSaysSoAtItsEnd() {
    #expect(
        reasonLine(text("Raise the cap"), otherwise: appWords, source: .trial)
            == "raise the cap (trial copy)")
    #expect(reasonLine(nil, otherwise: appWords, source: .trial) == "change a setting (trial copy)")
}

@Test func theCutNeverTakesTheTrialCopysMark() {
    let long = String(repeating: "x", count: Limits.promptReasonCharacters)
    let line = reasonLine(text(long), otherwise: appWords, source: .trial)
    #expect(line.count == Limits.promptReasonCharacters)
    #expect(line.hasSuffix("x… (trial copy)"))
}

// macOS writes "<app> is trying to <line>." around the line, so a question's
// own question mark would end it "?.".
@Test func theLinesOwnEndMarksAreDropped() {
    #expect(
        reasonLine(text("Push this change to site-tools?"), otherwise: appWords, source: .service)
            == "push this change to site-tools")
    #expect(reasonLine(text("Delete it?!. "), otherwise: appWords, source: .service) == "delete it")
    #expect(reasonLine(text("?"), otherwise: appWords, source: .service) == "")
}

@Test func aFirstWordThatIsMoreThanASentencesStartKeepsItsCapital() {
    #expect(
        reasonLine(text("SSH into the build box"), otherwise: appWords, source: .service)
            == "SSH into the build box")
    #expect(
        reasonLine(text("I want to send it"), otherwise: appWords, source: .service)
            == "I want to send it")
    #expect(
        reasonLine(text("2 files to delete"), otherwise: appWords, source: .service)
            == "2 files to delete")
}
