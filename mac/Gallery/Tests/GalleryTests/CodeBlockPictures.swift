// A picture of a reply's code block past 24 lines: its language in the
// header with Wrap and Copy, a line too long for the box running off its
// edge to scroll sideways, and the block folded to its first 16 lines with
// "Show all" under them. Every line is made up.

import Core
import Design
import SwiftUI
import Testing

@testable import Screens

/// A made-up script of 30 lines, its second line long.
private let madeUpScript: [[TextPiece]] =
    [
        [.shown("def total(invoices):")],
        [
            .shown(
                "    # Add the amounts of the invoices that are not paid yet, in the order the folder lists them."
            )
        ],
    ] + (1...28).map { [.shown("    amount_\($0) = invoices[\($0)].amount")] }

@Test @MainActor func aFoldedCodeBlock() {
    let view = whitePage {
        CodeBlockView(
            block: CodeBlock(language: "Python", lines: madeUpScript), role: .chatCode)
    }
    expectPicture(of: view, named: "CodeBlock", in: "blocks")
}
