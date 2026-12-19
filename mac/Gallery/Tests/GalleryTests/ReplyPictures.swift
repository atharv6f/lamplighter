// A picture of a chat's reply in each form the parser reads: headings, a
// paragraph with bold, italic, inline code, a link and an address, a list to
// three levels, tasks with a struck word, a block of code, a quote, a rule
// and a table. Every word is made up.

import Core
import Design
import SwiftUI
import Testing

@testable import Screens

private func words(_ text: String, _ style: SpanStyle = []) -> Span {
    Span(.shown(text), style)
}

/// A made-up reply in every form, as the parser gives it.
private let madeUpReply: [TextBlock] = [
    .heading(size: 1, [words("Invoices for 2026")]),
    .paragraph([
        [
            words("I added a "), words("summary line", .bold), words(" to "),
            words("nine", .italic), words(" invoices in "), words("work/invoices/2026", .code),
            words(", as the "),
            Span(.shown("made-up guide"), link: "https://example.invalid/guide"),
            words(" asks, and as "), words("https://example.invalid/notes", .address),
            words(" says."),
        ]
    ]),
    .heading(size: 2, [words("What I left")]),
    .listItem(level: 1, marker: .bullet, [words("Three files that were not invoices")]),
    .listItem(level: 2, marker: .bullet, [words("inv-notes.txt")]),
    .listItem(level: 3, marker: .bullet, [words("its copy")]),
    .listItem(level: 1, marker: .number("1"), [words("Read each file")]),
    .listItem(level: 1, marker: .number("2"), [words("Wrote the line")]),
    .listItem(level: 1, marker: .task(done: true), [words("Filed the January ones")]),
    .listItem(
        level: 1, marker: .task(done: false),
        [words("Check the "), words("March", .struck), words(" April totals")]),
    .code(
        CodeBlock(
            language: "Text", lines: [[.shown("Total: 1,240.00")], [.shown("Due: 31 December")]])),
    .quote([[words("The folder is checked again after each run.")]]),
    .rule,
    .table([
        [[words("File")], [words("Amount")], [words("Due")]],
        [[words("inv-2026-01.txt")], [words("120.00")], [words("15 January")]],
        [[words("inv-2026-02.txt")], [words("80.00")], [words("15 February")]],
    ]),
]

@Test @MainActor func aFormattedReply() {
    let view = whitePage {
        FormattedReply(blocks: madeUpReply, roles: .chatReply)
    }
    expectPicture(of: view, named: "FormattedReply", in: "blocks")
}
