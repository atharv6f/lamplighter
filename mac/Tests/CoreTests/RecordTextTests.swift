// A record's plain string as a state holds it: drawn character for
// character with unseen characters spelled out, a host's letters outside
// plain ASCII marked, and its characters taken out in named files only.

import Core
import Testing

@Test func aRecordStringIsDrawnCharacterForCharacterAndNeverFormatted() {
    let name = RecordText("**Trip** to [Lisbon](https://example.invalid)")
    #expect(name.drawnPieces == [.shown("**Trip** to [Lisbon](https://example.invalid)")])
    #expect(name.look == .plain)
}

@Test func itsUnseenCharactersAreSpelledOutInEveryLook() {
    for look in [RecordText.Look.plain, .mono, .host] {
        #expect(
            RecordText("notes\u{202E}dm.exe", look: look).drawnPieces
                == [.shown("notes"), .unseen("RIGHT-TO-LEFT OVERRIDE"), .shown("dm.exe")],
            "\(look)")
    }
}

@Test func aHostMarksEachRunOutsidePlainASCII() {
    // The second letter is a Cyrillic a, which looks like the Latin one.
    #expect(
        RecordText("p\u{430}yp\u{430}\u{43B}.example", look: .host).drawnPieces
            == [
                .shown("p"), .outsideASCII("\u{430}"), .shown("yp"),
                .outsideASCII("\u{430}\u{43B}"),
                .shown(".example"),
            ])
    #expect(
        RecordText("bücher.example\u{200B}", look: .host).drawnPieces
            == [
                .shown("b"), .outsideASCII("ü"), .shown("cher.example"),
                .unseen("ZERO WIDTH SPACE"),
            ])
    #expect(
        RecordText("example.\u{440}\u{444}", look: .host).drawnPieces
            == [.shown("example."), .outsideASCII("\u{440}\u{444}")])
    #expect(
        RecordText("example.invalid", look: .host).drawnPieces == [.shown("example.invalid")])
}

@Test func onlyAHostIsMarked() {
    #expect(RecordText("bücher", look: .plain).drawnPieces == [.shown("bücher")])
    #expect(RecordText("bücher", look: .mono).drawnPieces == [.shown("bücher")])
}

@Test func twoRecordTextsAreTheSameOnlyWithTheSameCharactersAndLook() {
    #expect(RecordText("made-up-id", look: .mono) == RecordText("made-up-id", look: .mono))
    #expect(RecordText("made-up-id", look: .mono) != RecordText("made-up-id"))
    #expect(RecordText("made-up-id") != RecordText("made-up-ID"))
}

/// Only the core's text code, the line of reason in the Mac's prompt, what a
/// notification says and the two views of text take a text's characters out as pieces, and only
/// the view of a marked text, with the formatted reply and the runs and
/// code blocks it draws, hands pieces to the selectable text. The mark on a
/// word a search found makes a selectable text too, from one already drawn.
@Test func onlyTheTextFilesTakeTheCharactersOut() throws {
    let readers: [String: Set<String>] = [
        #"\.drawnPieces\b"#: [
            "Core/Alerts/AlertText.swift", "Screens/Text/RecordTextView.swift",
        ],
        #"\bpieces\((of|ofPlain):"#: [
            "Core/Text/RecordText.swift", "Core/Text/Formatting.swift", "Core/Ask/ReasonLine.swift",
            "Core/Alerts/AlertText.swift", "Screens/Text/MarkedTextView.swift",
        ],
        #"\b(ShownText|SelectableText)\("#: [
            "Screens/Text/MarkedTextView.swift", "Screens/Text/FormattedReply.swift",
            "Screens/Text/ReplyRunText.swift", "Screens/Text/CodeBlockView.swift",
            "Screens/Text/FoundWords.swift",
        ],
    ]
    for (pattern, allowed) in readers {
        let regex = try Regex(pattern)
        var found: Set<String> = []
        for target in try targetFolders() {
            for file in swiftFiles(of: target) where !file.hasPrefix("Core/Text/Unseen.swift") {
                if try source(of: file).contains(regex) { found.insert(file) }
            }
        }
        #expect(found == allowed, "\(pattern)")
    }
}
