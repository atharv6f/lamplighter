// Pictures of a reply's Mermaid block: its diagram drawn by the Mermaid the
// app carries in its hidden page, on the day ground and on the dark
// one. The diagram is made up.

import Core
import Design
import Foundation
import SwiftUI
import Testing

@testable import Screens

/// A made-up flow of four steps.
private let madeUpFlow = """
    flowchart LR
        A[Invoice arrives] --> B{Paid already?}
        B -- yes --> C[File it]
        B -- no --> D[Ask before paying]
    """

private var madeUpBlock: CodeBlock {
    CodeBlock(
        language: "Mermaid", lines: madeUpFlow.split(separator: "\n").map { [.shown(String($0))] })
}

/// Draws both pictures, with a far longer limit than the app's: the other
/// picture tests hold the main thread for up to a minute, and a draw waits
/// for it all that time.
@MainActor private let patientRenderer = DiagramRenderer(timeLimit: .seconds(120))

@Test @MainActor func aDrawnDiagram() async throws {
    let pdf = try #require(
        await patientRenderer.picture(
            of: madeUpBlock.text, on: Palette.pageGround(on: .day, in: .light)))
    let view = whitePage { CodeBlockView(block: madeUpBlock, role: .chatCode, drawn: pdf) }
    expectPicture(of: view, named: "Diagram", in: "blocks")
}

@Test @MainActor func aDrawnDiagramOnTheDarkGround() async throws {
    let pdf = try #require(
        await patientRenderer.picture(
            of: madeUpBlock.text, on: Palette.pageGround(on: .night, in: .light)))
    let view = CodeBlockView(block: madeUpBlock, role: .chatCode, drawn: pdf)
        .padding(24)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Palette.night)
        .environment(\.ground, .night)
    expectPicture(of: view, named: "DiagramPrivate", in: "blocks")
}
