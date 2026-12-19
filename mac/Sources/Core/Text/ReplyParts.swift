// A formatted reply cut into the parts the view draws: runs of text, which
// one selectable view draws whole so a single drag selects across their
// blocks, and the boxes between them, which carry their own controls and
// scroll sideways, as no line of a text view can. Also the reply as plain
// text, for the Copy under it.

/// One part of a formatted reply, in order.
public enum ReplyPart: Sendable, Equatable {
    /// Blocks of running text, one after another: paragraphs, headings,
    /// list items, quotes and rules.
    case run([TextBlock])
    /// Code, in a box of its own.
    case code(CodeBlock)
    /// A table, in a box of its own.
    case table([[InlineText]])
}

/// The blocks in parts: each run of running text gathered, each code block
/// and table on its own.
public func replyParts(_ blocks: [TextBlock]) -> [ReplyPart] {
    var parts: [ReplyPart] = []
    var run: [TextBlock] = []
    for block in blocks {
        let boxed: ReplyPart
        switch block {
        case .code(let block): boxed = .code(block)
        case .table(let rows): boxed = .table(rows)
        case .paragraph, .heading, .listItem, .quote, .rule:
            run.append(block)
            continue
        }
        if !run.isEmpty { parts.append(.run(run)) }
        run = []
        parts.append(boxed)
    }
    if !run.isEmpty { parts.append(.run(run)) }
    return parts
}

/// The reply as plain text: its words without the marks that formatted
/// them, a block to a paragraph, a list item led by its bullet or number,
/// and a table's cells apart by tabs, so it pastes into a note or a sheet.
/// An unseen character is spelled out as its name in brackets, as every
/// copy in the app gives it.
public func plainText(of blocks: [TextBlock]) -> String {
    var text = ""
    for (index, block) in blocks.enumerated() {
        if index > 0 {
            // A list's items stand on lines of their own, without a blank
            // line between them.
            let bothItems = isListItem(blocks[index - 1]) && isListItem(block)
            text += bothItems ? "\n" : "\n\n"
        }
        text += plainText(of: block)
    }
    return text
}

private func isListItem(_ block: TextBlock) -> Bool {
    if case .listItem = block { return true }
    return false
}

private func plainText(of block: TextBlock) -> String {
    switch block {
    case .paragraph(let lines), .quote(let lines):
        lines.map(plainText(of:)).joined(separator: "\n")
    case .heading(_, let line):
        plainText(of: line)
    case .code(let block):
        block.text
    case .listItem(let level, let marker, let line):
        String(repeating: "    ", count: level - 1) + plainMarker(marker) + " "
            + plainText(of: line)
    case .rule:
        "---"
    case .table(let rows):
        tableText(rows)
    }
}

/// What starts a list's item as drawn: a bullet, its number as the text
/// wrote its digits, or a task's box, ticked when it is done.
public func listMarker(_ marker: ListMarker) -> String {
    switch marker {
    case .bullet: "\u{2022}"
    case .number(let digits): digits + "."
    case .task(let done): done ? "\u{2611}" : "\u{2610}"
    }
}

/// What starts a list's item in plain text: as drawn, but a task's box in
/// brackets, `[x]` or `[ ]`, which any note can show. A copy as Markdown
/// keeps the reply's own `- [x]`.
public func plainMarker(_ marker: ListMarker) -> String {
    switch marker {
    case .task(let done): done ? "[x]" : "[ ]"
    case .bullet, .number: listMarker(marker)
    }
}

/// A line's words without their marks, each link's address in brackets
/// after its words.
func plainText(of line: InlineText) -> String {
    var text = ""
    for (index, span) in line.enumerated() {
        text += plainText(ofPieces: [span.piece])
        let next = line.indices.contains(index + 1) ? line[index + 1].link : nil
        if let link = span.link, next != link { text += " (\(link))" }
    }
    return text
}

/// Pieces as plain text, each unseen character spelled out as its name in
/// brackets.
func plainText(ofPieces pieces: [TextPiece]) -> String {
    pieces.map { piece in
        switch piece {
        case .shown(let characters), .outsideASCII(let characters): characters
        case .unseen(let name): "[\(name)]"
        }
    }.joined()
}
