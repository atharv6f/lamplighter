// A reply's body in the forms the core's parser read: paragraphs, headings,
// code, lists, quotes, rules and tables. Its running text is drawn by one
// selectable text per run, piece by piece, so an unseen character keeps its
// mark and nothing in a reply can be pressed: a link's address is words.
// Code and tables are boxes of their own between the runs. The marked text
// view draws this, and only for the body of a reply.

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

/// The parts of a formatted reply, one under another: each run of running
/// text one selectable text, and each code block and table a box.
struct FormattedReply: View {
    let blocks: [TextBlock]
    let roles: ReplyRoles
    @Environment(\.ground) private var ground

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(Array(replyParts(blocks).enumerated()), id: \.offset) { _, part in
                view(of: part)
            }
        }
    }

    @ViewBuilder private func view(of part: ReplyPart) -> some View {
        switch part {
        case .run(let run):
            SelectableText(shown: ShownText(run: run, roles: roles, ground: ground))
        case .code(let lines):
            CodeBox {
                SelectableText(
                    shown: ShownText(
                        lines: lines.map { $0.map { Span($0) } }, role: roles.code, ground: ground))
            }
        case .table(let rows):
            ReplyTable(rows: rows, role: roles.body, ground: ground)
        }
    }
}

/// A plain grid, its header row in the heavier weight.
private struct ReplyTable: View {
    let rows: [[InlineText]]
    let role: TextRole
    let ground: Ground

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: Space.inCard, verticalSpacing: Space.related) {
            ForEach(Array(rows.enumerated()), id: \.offset) { number, cells in
                GridRow {
                    ForEach(Array(cells.enumerated()), id: \.offset) { _, cell in
                        let runs =
                            number == 0 ? cell.map { Span($0.piece, $0.style.union(.bold)) } : cell
                        SelectableText(shown: ShownText(lines: [runs], role: role, ground: ground))
                    }
                }
            }
        }
    }
}

extension ShownText {
    /// Lines of runs, one under another within one paragraph, each run in
    /// its look: bold sets it heavier, italic sets it in the italic face,
    /// inline code is set in the mono on a tint, and an address in the mono.
    init(lines: [InlineText], role: TextRole, ground: Ground) {
        let drawn = NSMutableAttributedString()
        for (number, line) in lines.enumerated() {
            if number > 0 {
                // A line separator breaks the line without ending the
                // paragraph, so its spacing comes only after the last line.
                var attributes = role.appKitAttributes
                attributes[.copiedAs] = CopiedAs("\n")
                drawn.append(NSAttributedString(string: "\u{2028}", attributes: attributes))
            }
            for span in line {
                drawn.append(Self.run(span, role: role, ground: ground))
            }
        }
        self.drawn = drawn
    }

    private static func run(_ span: Span, role: TextRole, ground: Ground) -> NSAttributedString {
        let mono = span.style.contains(.code) || span.style.contains(.address)
        var look = mono ? role.inMono : role
        let run: NSMutableAttributedString
        if case .shown = span.piece {
            if span.style.contains(.bold) { look = look.heavier }
            let words = ShownText([span.piece], role: look).drawn
            run = NSMutableAttributedString(
                attributedString: span.style.contains(.italic) ? words.italicized() : words)
        } else {
            // An unseen character keeps its mark whatever the look around it.
            run = NSMutableAttributedString(
                attributedString: ShownText([span.piece], role: look).drawn)
        }
        if span.style.contains(.code) {
            let tint = ground == .night ? Palette.night2 : Palette.fill
            run.addAttribute(
                .drawnBehind, value: DrawnBehind(.codeTint, colour: tint),
                range: NSRange(location: 0, length: run.length))
        }
        return run
    }
}
