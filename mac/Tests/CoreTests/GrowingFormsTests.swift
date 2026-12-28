// The forms of a reply while it is written: at every moment what the parser
// reads from the whole text, with most of it read only once.

import LinkRecords
import Testing

@testable import Core

private func reply(_ text: String, unseen: [Unseen] = [], source: TextSource = .model)
    -> MarkedText
{
    MarkedText(text: text, source: source, unseen: unseen, cut: false)
}

/// A made-up reply with every form in it, and the places where one could be
/// cut too early.
private let made = """
    Made up, in **two** lines.\r
    The second.

    # A heading

    Under it.

    - one

    - two
      - inner

    1. first

    After the list, `code`.

    ```swift
    let made = "up"

    # no heading
    ```

    | Name | Count |
    | --- | ---: |
    | Tea | 4 |

    > said
    > twice

    ---

        four spaces

    The end, with \u{1F469}\u{200D}\u{1F680} in it.


    Last | words
    """

/// The text as the service sends it, piece after piece.
private func pieces(of text: String, by count: Int) -> [String] {
    let scalars = Array(text.unicodeScalars)
    return stride(from: 0, through: scalars.count, by: count).map { end in
        var piece = String.UnicodeScalarView()
        piece.append(contentsOf: scalars[..<end])
        return String(piece)
    }
}

@Test(arguments: [1, 7, 60]) func aGrowingTextReadsAsTheWholeOfItDoes(count: Int) {
    var forms = GrowingForms()
    for piece in pieces(of: made, by: count) {
        forms.take(reply(piece))
        #expect(forms.blocks(of: reply(piece)) == formattedReply(reply(piece)), "\(piece)")
    }
    #expect(forms.settled.count > 1)
}

@Test func whatIsSettledStaysAsItIsAndOnlyTheEndIsReadAgain() {
    var forms = GrowingForms()
    var text = ""
    var before: [SettledStretch] = []
    for number in 0..<50 {
        text += "Made-up paragraph \(number).\n\n"
        forms.take(reply(text))
        #expect(Array(forms.settled.prefix(before.count)) == before)
        #expect(forms.tail.count <= 2)
        before = forms.settled
    }
    #expect(forms.settled.map(\.id) == Array(0..<forms.settled.count))
}

@Test func noCutPartsTwoItemsOfAListOrAHeadingFromItsText() {
    var forms = GrowingForms()
    let list = "- one\n\n- two\n\n- three\n\n"
    forms.take(reply(list))
    #expect(forms.settled.isEmpty)
    // The start of a line is not enough to know that the list has ended.
    forms.take(reply(list + "-"))
    #expect(forms.settled.isEmpty)
    forms.take(reply(list + "Text\n"))
    #expect(forms.settled.map(\.blocks.count) == [3])
    var headed = GrowingForms()
    headed.take(reply("# Heading\n\nText\n\nMore\n"))
    #expect(headed.settled.map(\.blocks.count) == [2])
}

@Test func unseenCharactersKeepTheirMarksInEveryStretch() {
    let text = "One\u{200B}.\n\nTwo\u{200B}.\n\nThree\u{200B}.\n"
    let marks = [3, 10, 19].map { Unseen(start: $0, end: $0 + 1, name: "ZERO WIDTH SPACE") }
    var forms = GrowingForms()
    forms.take(reply("One\u{200B}.\n\nTwo\n", unseen: [marks[0]]))
    #expect(forms.settled.count == 1)
    forms.take(reply(text, unseen: marks))
    #expect(
        forms.blocks(of: reply(text, unseen: marks)) == formattedReply(reply(text, unseen: marks)))
    // The same words with other marks are read from the start.
    let other = reply(text, unseen: Array(marks.dropFirst()))
    forms.take(other)
    #expect(forms.blocks(of: other) == formattedReply(other))
}

@Test func aMarkThatLiesAcrossACutIsReadWhole() {
    // The mark holds the blank line and the first letter after it.
    let text = "One.\n\nTwo.\nMore.\n"
    let mark = [Unseen(start: 4, end: 7, name: "MADE-UP MARK")]
    var forms = GrowingForms()
    for count in [8, 12, 18] {
        let piece = reply(String(text.prefix(count)), unseen: mark)
        forms.take(piece)
        #expect(forms.blocks(of: piece) == formattedReply(piece))
    }
}

@Test func anotherTextIsReadFromItsStart() {
    var forms = GrowingForms()
    forms.take(reply("One.\n\nTwo.\n\nThree.\n"))
    #expect(!forms.settled.isEmpty)
    forms.take(reply("Another."))
    #expect(forms.blocks(of: reply("Another.")) == formattedReply(reply("Another.")))
    #expect(forms.settled.isEmpty)
    #expect(forms.blocks(of: reply("One.")) == nil)
}

@Test func aTextThatIsNotTheModelsOrIsTooLongIsLeftPlain() {
    var forms = GrowingForms()
    forms.take(reply("# Made up", source: .outside))
    #expect(!forms.isFormatted)
    let long = String(repeating: "Made up.\n\n", count: Limits.formattedCharacters / 10)
    forms.take(reply(long))
    #expect(forms.isFormatted)
    forms.take(reply(long + "More than the limit."))
    #expect(!forms.isFormatted)
    #expect(forms.blocks(of: reply(long)) == nil)
}
