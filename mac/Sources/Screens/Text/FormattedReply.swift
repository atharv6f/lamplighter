// A reply's body in the forms the core's parser read: paragraphs, headings,
// code, lists, quotes, rules and tables. Its running text is drawn by one
// selectable text per run, piece by piece, so an unseen character keeps its
// mark. The only thing in a reply that can be pressed is a link whose
// address passed the web address check: a press opens a card that shows
// the address in full before anything opens. Any other link's address is
// words.
// Code and tables are boxes of their own between the runs, with their own
// controls. The marked text view draws this, and only for a text the model
// wrote: a chat's reply, or another page's text Lamplighter wrote.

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
    /// Whether running text stands on whole lines, with an empty line where
    /// blocks part, so a view that shows only some of its lines can end
    /// between two of them. Its roles must share one line height.
    var onWholeLines = false

    /// The roles on a ground.
    func on(_ ground: Ground) -> ReplyRoles {
        ReplyRoles(
            body: body.on(ground), headings: headings.map { $0.on(ground) },
            code: code.on(ground), quote: quote.on(ground), onWholeLines: onWholeLines)
    }
}

/// The parts of a formatted reply, one under another: each run of running
/// text one selectable text, and each code block and table a box.
struct FormattedReply: View {
    let blocks: [TextBlock]
    let roles: ReplyRoles
    @Environment(\.ground) private var ground
    @Environment(\.foundWord) private var foundWord

    /// The parts, with the place of the one that holds the found word.
    private var cut: (parts: [ReplyPart], found: Int?) {
        guard let foundWord else { return (replyParts(blocks), nil) }
        return replyParts(blocks, settingApart: foundWord)
    }

    var body: some View {
        let cut: (parts: [ReplyPart], found: Int?) = self.cut
        VStack(alignment: .leading, spacing: Space.blocks) {
            ForEach(Array(cut.parts.enumerated()), id: \.offset) { index, part in
                if index == cut.found {
                    view(of: part, marking: foundWord).id(FoundWordPart())
                } else {
                    view(of: part, marking: nil)
                }
            }
        }
    }

    /// A part, with the found word marked in it when it is running text.
    @ViewBuilder private func view(of part: ReplyPart, marking word: String?) -> some View {
        switch part {
        case .run(let run):
            SelectableText(shown: ShownText(run: run, roles: roles, ground: ground).marking(word))
        case .code(let block):
            CodeBlockView(block: block, role: roles.code)
        case .table(let rows):
            ReplyTable(rows: rows, role: roles.body, ground: ground)
        }
    }
}

/// A table in a box: a line under each row, the header in the heavier
/// weight on the fill, every second row tinted, and a column of figures set
/// to the right in even figures. A table wider than the reply scrolls
/// sideways. "Copy table" under it gives it as tab-separated text.
private struct ReplyTable: View {
    let rows: [[InlineText]]
    let role: TextRole
    let ground: Ground

    var body: some View {
        VStack(alignment: .trailing, spacing: Space.inControl) {
            ViewThatFits(in: .horizontal) {
                boxed.fixedSize()
                ScrollView(.horizontal) { boxed }
            }
            CopyButton(text: { tableText(rows) }, words: TextWords.copyTable) { icon, words in
                Phrase(words, TextRole.tableControl.on(ground), icon: icon)
                    .padding(.horizontal, Space.related)
                    .padding(.vertical, Space.inControl)
            }
            .buttonStyle(.press(.mark(radius: Radius.small)))
            .accessibilityLabel(Text(verbatim: TextWords.copyTheTable.text))
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// The grid in its box.
    private var boxed: some View {
        grid
            .clipShape(RoundedRectangle(cornerRadius: Radius.control))
            .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(edge))
    }

    private var grid: some View {
        let figures = figureColumns(rows)
        let columns = rows.first?.count ?? 0
        return Grid(alignment: .leading, horizontalSpacing: 0, verticalSpacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.offset) { number, cells in
                if number > 0 {
                    Rectangle().fill(edge).frame(height: 1).gridCellUnsizedAxes(.horizontal)
                }
                GridRow {
                    ForEach(0..<columns, id: \.self) { column in
                        cell(cells, column, row: number, toTheRight: figures.contains(column))
                    }
                }
            }
        }
    }

    /// One cell, as tall as its row and as wide as its column, on its row's
    /// ground. A row with fewer cells than the header ends in empty ones.
    private func cell(_ cells: [InlineText], _ column: Int, row: Int, toTheRight: Bool)
        -> some View
    {
        let alignment: Alignment = toTheRight ? .trailing : .leading
        return Group {
            if cells.indices.contains(column) {
                SelectableText(
                    shown: ShownText(
                        cell: cells[column], header: row == 0, evenFigures: toTheRight,
                        role: role, ground: ground))
            } else {
                Color.clear.frame(width: 0, height: 0)
            }
        }
        .padding(.horizontal, Space.blocks)
        .padding(.vertical, Space.related)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: alignment)
        .background(fill(ofRow: row))
        .gridColumnAlignment(toTheRight ? .trailing : .leading)
    }

    /// The header on the fill, and every second row under it tinted.
    private func fill(ofRow row: Int) -> Color {
        let night = ground == .night
        if row == 0 { return night ? Palette.night2 : Palette.fill }
        guard row.isMultiple(of: 2) else { return .clear }
        return night ? Palette.nrowTint : Palette.rowTint
    }

    private var edge: Color {
        ground == .night ? Palette.nline : Palette.line
    }
}

extension ShownText {
    /// A table's cell: a header's words in the heavier weight, and a
    /// column of figures in even figures.
    fileprivate init(
        cell: InlineText, header: Bool, evenFigures: Bool, role: TextRole, ground: Ground
    ) {
        let runs = header ? cell.map { Span($0.piece, $0.style.union(.bold), link: $0.link) } : cell
        let drawn = NSMutableAttributedString(
            attributedString: ShownText(lines: [runs], role: role, ground: ground).drawn)
        if evenFigures { drawn.useEvenFigures() }
        self.drawn = drawn
    }
}

extension TextRole {
    /// The words of a table's control, quieter than the table.
    fileprivate static let tableControl = TextRole(.small, Palette.ink2, night: Palette.ntext2)
}

extension ShownText {
    /// Lines of runs, one under another within one paragraph, each run in
    /// its look: bold sets it heavier, italic sets it in the italic face,
    /// struck words get a line through them, inline code is set in the mono
    /// on a tint, and an address in the mono. Link words carry their
    /// address, which shows when the pointer rests on them.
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
        if let address = span.link {
            let whole = NSRange(location: 0, length: run.length)
            run.addAttribute(.link, value: ReplyLink(address), range: whole)
            run.addAttribute(.toolTip, value: address, range: whole)
        }
        if span.style.contains(.struck) {
            run.addAttribute(
                .strikethroughStyle, value: NSUnderlineStyle.single.rawValue,
                range: NSRange(location: 0, length: run.length))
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
