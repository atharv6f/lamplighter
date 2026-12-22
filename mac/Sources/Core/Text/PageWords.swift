// What a web page says, read from the text the web tools save of it. That
// text is Markdown under a few lines about the fetch, which is what a model
// reads best and a person does not. The words stay a text from outside: no
// mark of the page's own is ever drawn as formatting, and no link of its own
// is offered.

import LinkRecords

/// The words of a page, a paragraph to a line, without its marks, the
/// addresses its links go to and the lines about the fetch. The text must have
/// no hidden characters left. One too long to read for its marks is given as
/// it is.
func pageWords(_ text: MarkedText) -> MarkedText {
    guard text.text.unicodeScalars.count <= Limits.formattedCharacters else { return text }
    let page = MarkedText(
        text: withoutFetchLines(text.text), source: text.source, unseen: [], cut: text.cut,
        whole: text.whole)
    let steps = ParserSteps()
    let read = blocks(of: units(of: page, steps: steps), steps: steps)
    return MarkedText(
        text: plainText(of: read.filter { $0 != .rule }.map(withoutAddresses)),
        source: text.source, unseen: [], cut: text.cut, whole: text.whole)
}

/// The text without the lines a fetch puts over a page: its address, which
/// the step's own line says, the site's answer and the kind of file. The
/// page's title stays, as its first line.
private func withoutFetchLines(_ text: String) -> String {
    guard
        let fetched = text.prefixMatch(
            of: /URL: [^\n]*\nStatus: [^\n]*\nType: [^\n]*\n(?:Title: ([^\n]*)\n)?/)
    else { return text }
    let page = String(text[fetched.range.upperBound...])
    return fetched.1.map { $0 + "\n" + page } ?? page
}

/// The block with its links' words and not where they go.
private func withoutAddresses(_ block: TextBlock) -> TextBlock {
    switch block {
    case .paragraph(let lines): .paragraph(lines.map(words))
    case .heading(let size, let line): .heading(size: size, words(line))
    case .listItem(let level, let marker, let line):
        .listItem(level: level, marker: marker, words(line))
    case .quote(let lines): .quote(lines.map(words))
    case .table(let rows): .table(rows.map { $0.map(words) })
    case .code, .rule: block
    }
}

/// The line's words. A link that is safe to open carries its address beside its
/// words. For any other the parser writes the address out after a space, and
/// both go.
private func words(_ line: InlineText) -> InlineText {
    var kept: InlineText = []
    for span in line {
        guard span.style.contains(.address) else {
            kept.append(Span(span.piece, span.style))
            continue
        }
        if let last = kept.last, case .shown(let words) = last.piece, words.hasSuffix(" ") {
            kept[kept.count - 1] = Span(.shown(String(words.dropLast())), last.style)
        }
    }
    return kept
}
