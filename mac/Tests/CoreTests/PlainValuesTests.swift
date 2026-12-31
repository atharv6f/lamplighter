// A file and a page in a call's values, as the card and the page of a sent thing
// say them.

import LinkRecords
import Testing

@testable import Core

private let hash = String(repeating: "a", count: 64)

private func read(_ name: String, _ text: String, cut: Bool = false) -> String {
    Argument(
        name: name, value: MarkedText(text: text, source: .model, unseen: [], cut: cut)
    ).asRead.value.text
}

private func file(_ name: String, more: String = "") -> String {
    #"{"media_type": "made-up/word", "name": "\#(name)", "sha256": "\#(hash)", "size": 14000\#(more)}"#
}

@Test func aFileIsSaidByItsNameAndSize() {
    #expect(read("file", file("Picnic plan.docx")) == "Picnic plan.docx, 14.0 KB")
}

@Test func aPageIsSaidByItsTitleAndWords() {
    let page = #"[{"content": "Bring bread.\nAnd jam.", "properties": {"title": "Picnic"}}]"#
    #expect(read("pages", page) == "Picnic\n\nBring bread.\nAnd jam.")
}

@Test(arguments: [
    // More than a file, two pages, a page with more than words, and characters the
    // owner can't see.
    file("Plan.docx", more: #", "note": "and this""#),
    #"[{"content": "a", "properties": {"title": "b"}}, {"content": "c", "properties": {"title": "d"}}]"#,
    #"[{"content": "a", "properties": {"title": "b"}, "icon": "c"}]"#,
    #"[{"content": "a", "properties": {"title": "b", "Owner": "c"}}]"#,
    file(#"Plan\u202Excod.exe"#), file(#"Plan\u00A0.docx"#), file(#"Plan\u3164.docx"#),
])
func aValueWithMoreToItStaysAsItWasSent(value: String) {
    #expect(read("file", value) == value)
}

@Test func aCutValueStaysAsItWasSent() {
    #expect(read("file", file("Plan.docx"), cut: true) == file("Plan.docx"))
}
