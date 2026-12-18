// A reply's body in the forms the core's parser read: paragraphs, headings,
// code, lists, quotes, rules and tables. Every run of words is still drawn
// by the selectable text, piece by piece, so an unseen character keeps its
// mark and nothing in a reply can be pressed: a link's address is words.
// The marked text view draws this, and only for the body of a reply.

import AppKit
import Core
import Design
import SwiftUI

/// The roles a formatted reply's blocks are set in.
struct ReplyRoles: Sendable {
    /// Paragraphs, list items and table cells.
    let body: TextRole
    /// The headings, of sizes 1, 2 and 3.
    let headings: [TextRole]
    /// A fenced block of code.
    let code: TextRole
    /// Quoted lines.
    let quote: TextRole

    /// The roles on a ground.
    func on(_ ground: Ground) -> ReplyRoles {
        ReplyRoles(
            body: body.on(ground), headings: headings.map { $0.on(ground) },
            code: code.on(ground), quote: quote.on(ground))
    }
}

/// The blocks of a formatted reply, one under another.
struct FormattedReply: View {
    let blocks: [TextBlock]
    let roles: ReplyRoles
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                view(of: block)
            }
        }
    }

    @ViewBuilder private func view(of block: TextBlock) -> some View {
        switch block {
        case .paragraph(let lines):
            words(lines, roles.body)
        case .heading(let size, let line):
            words([line], roles.headings[min(max(size, 1), roles.headings.count) - 1])
                .accessibilityAddTraits(.isHeader)
        case .code(let lines):
            CodeBox {
                SelectableText(
                    shown: ShownText(lines: lines.map { $0.map { Span($0) } }, role: roles.code))
            }
        case .listItem(let level, let marker, let line):
            // The selectable text gives SwiftUI no baseline, and sets its
            // first line lower than a plain text does. So the marker is a
            // selectable text too, and the two tops align their first lines.
            HStack(alignment: .top, spacing: Space.related) {
                words([[Span(.shown(Self.words(of: marker)))]], roles.body).fixedSize()
                words([line], roles.body)
            }
            .padding(.leading, CGFloat(level - 1) * Space.cards)
        case .quote(let lines):
            HStack(alignment: .top, spacing: Space.blocks) {
                Rectangle().fill(lineColour).frame(width: 2)
                words(lines, roles.quote)
            }
            .fixedSize(horizontal: false, vertical: true)
        case .rule:
            Rectangle().fill(lineColour).frame(height: 1)
        case .table(let rows):
            ReplyTable(rows: rows, role: roles.body)
        }
    }

    private var lineColour: Color { ground == .night ? Palette.nline : Palette.line2 }

    private func words(_ lines: [InlineText], _ role: TextRole) -> SelectableText {
        SelectableText(shown: ShownText(lines: lines, role: role))
    }

    /// What starts a list's item: a bullet, or its number as the text wrote
    /// its digits.
    static func words(of marker: ListMarker) -> String {
        switch marker {
        case .bullet: "\u{2022}"
        case .number(let digits): digits + "."
        }
    }
}

/// A plain grid, its header row in the heavier weight.
private struct ReplyTable: View {
    let rows: [[InlineText]]
    let role: TextRole

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: Space.inCard, verticalSpacing: Space.related) {
            ForEach(Array(rows.enumerated()), id: \.offset) { number, cells in
                GridRow {
                    ForEach(Array(cells.enumerated()), id: \.offset) { _, cell in
                        let runs =
                            number == 0 ? cell.map { Span($0.piece, $0.style.union(.bold)) } : cell
                        SelectableText(shown: ShownText(lines: [runs], role: role))
                    }
                }
            }
        }
    }
}

extension ShownText {
    /// Lines of runs, one under another, each run in its look: bold sets it
    /// heavier, italic slants it, and inline code and an address are set in
    /// the mono.
    init(lines: [InlineText], role: TextRole) {
        let drawn = NSMutableAttributedString()
        for (number, line) in lines.enumerated() {
            if number > 0 { drawn.append(ShownText([.shown("\n")], role: role).drawn) }
            for span in line {
                drawn.append(Self.run(span, role: role))
            }
        }
        self.drawn = drawn
    }

    private static func run(_ span: Span, role: TextRole) -> NSAttributedString {
        let mono = span.style.contains(.code) || span.style.contains(.address)
        var look = mono ? role.inMono : role
        // An unseen character keeps its mark whatever the look around it.
        guard case .shown = span.piece else { return ShownText([span.piece], role: look).drawn }
        if span.style.contains(.bold) { look = look.heavier }
        let run = ShownText([span.piece], role: look).drawn
        return span.style.contains(.italic) ? run.slanted() : run
    }
}
