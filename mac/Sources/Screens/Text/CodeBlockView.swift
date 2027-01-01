// A reply's code block, also used for a text that is code as a whole. A
// header names the language its fence wrote and holds Wrap and Copy, always
// shown rather than on hover, so they are found.
// Under it the lines are set in the mono: a long line scrolls sideways until
// Wrap wraps it, each wrapped part indented under the line's start, and a
// block past 24 lines folds to its first 16 until "Show all" is pressed.
// Copy always copies the whole block. The lines are coloured by what each
// part is when the app carries the grammar of the block's language.
//
// A Mermaid block shows its diagram drawn, with Code in the header to show
// the code instead. The code shows while the diagram is drawn, and stays,
// with a line saying so, when it cannot be drawn.

import AppKit
import Core
import Design
import SwiftUI
import Words

/// A code block of a formatted reply, or a whole text of code, in the box
/// the canvas draws it in.
struct CodeBlockView: View {
    let block: CodeBlock
    /// The role the lines are set in.
    let role: TextRole
    @Environment(\.ground) private var ground
    @Environment(\.colorScheme) private var look
    /// Whether long lines wrap, or scroll sideways.
    @State private var wraps = false
    /// Whether a folded block shows all its lines.
    @State private var showsAll = false
    /// Whether a diagram block shows its code rather than its diagram.
    @State private var showsCode = false
    /// A diagram block's diagram, once drawn or found not to draw.
    @State private var diagram: Diagram

    /// A diagram block's diagram.
    enum Diagram {
        case drawing
        case drawn(NSImage)
        case notDrawn
        /// Not drawn, as its code holds a character a reader cannot see.
        case holdsHidden
    }

    /// A block, its diagram drawn when it is shown; or, for a picture of
    /// the gallery, a diagram already drawn as a PDF. Its long lines scroll
    /// sideways until Wrap is pressed, unless they start wrapped.
    init(block: CodeBlock, role: TextRole, drawn: Data? = nil, wrapsAtFirst: Bool = false) {
        self.block = block
        self.role = role
        _wraps = State(initialValue: wrapsAtFirst)
        _diagram = State(
            initialValue: drawn.flatMap(NSImage.init(data:)).map(Diagram.drawn) ?? .drawing)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Rectangle().fill(edge).frame(height: 1)
            if block.isDiagram, !showsCode {
                diagramPart
            } else {
                codePart
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(fill))
        .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(edge))
        .clipShape(RoundedRectangle(cornerRadius: Radius.control))
        // Drawn again when the code changes, as while a reply is written.
        .task(id: DrawnFrom(code: block.text, ground: pageGround)) { await drawDiagram() }
    }

    /// The lines, and "Show all" under a folded block.
    @ViewBuilder private var codePart: some View {
        lines
        if block.foldedCount != nil, !showsAll {
            Button {
                showsAll = true
            } label: {
                Phrase(TextWords.showAllLines(block.lines.count), control)
                    .padding(.horizontal, Space.related)
                    .padding(.vertical, Space.inControl)
            }
            .buttonStyle(.press(.mark(radius: Radius.small)))
            .padding(.horizontal, Space.related)
            .padding(.bottom, Space.related)
        }
    }

    /// The diagram as drawn, or the code until it is drawn.
    @ViewBuilder private var diagramPart: some View {
        switch diagram {
        case .drawn(let image):
            Image(nsImage: image)
                .resizable()
                .aspectRatio(contentMode: .fit)
                .frame(maxWidth: image.size.width, alignment: .leading)
                .padding(Space.inCard)
                .accessibilityLabel(Text(verbatim: TextWords.drawnDiagram.text))
        case .drawing:
            codePart
        case .notDrawn:
            whyCodeShows(TextWords.diagramNotDrawn)
            codePart
        case .holdsHidden:
            whyCodeShows(TextWords.diagramHoldsHidden)
            codePart
        }
    }

    /// The line over a diagram's code saying why it shows instead.
    private func whyCodeShows(_ words: AppWords) -> some View {
        Phrase(words, control)
            .padding(.horizontal, Space.inCard)
            .padding(.top, Space.blocks)
    }

    /// What a diagram is drawn from.
    private struct DrawnFrom: Hashable {
        let code: String
        let ground: Palette.PageGround
    }

    /// Draws a diagram block's diagram when the block shows, and again when
    /// its code or ground changes.
    private func drawDiagram() async {
        guard block.isDiagram else { return }
        guard block.isDrawable else {
            diagram = .holdsHidden
            return
        }
        let pdf = await DiagramRenderer.shared.picture(of: block.text, on: pageGround)
        guard !Task.isCancelled else { return }
        diagram = pdf.flatMap(NSImage.init(data:)).map(Diagram.drawn) ?? .notDrawn
    }

    /// The ground a diagram is drawn on, this block's own.
    private var pageGround: Palette.PageGround { Palette.pageGround(on: ground, in: look) }

    /// The language, then Wrap and Copy.
    private var header: some View {
        HStack(spacing: Space.inControl) {
            if let language = block.language {
                RecordTextView(RecordText(language), role: TextRole.groupNote.on(ground))
            }
            Spacer(minLength: Space.related)
            if block.isDiagram {
                Button {
                    showsCode.toggle()
                } label: {
                    headerControl(showsCode ? TextWords.showDiagram : TextWords.showCode)
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
            }
            if showsLines {
                Button {
                    wraps.toggle()
                } label: {
                    headerControl(wraps ? TextWords.unwrap : TextWords.wrap)
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
            }
            CopyButton(text: { block.text }) { icon, words in headerControl(words, icon: icon) }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .accessibilityLabel(Text(verbatim: TextWords.copyTheCode.text))
        }
        .padding(.leading, Space.inCard)
        .padding(.trailing, Space.inControl)
        .padding(.vertical, Space.inControl)
    }

    private func headerControl(_ words: AppWords, icon: Icon? = nil) -> some View {
        Phrase(words, control, icon: icon)
            .padding(.horizontal, Space.related)
            .padding(.vertical, Space.inControl)
    }

    /// The lines, wrapped or on a sideways scroll.
    @ViewBuilder private var lines: some View {
        let shown = SelectableText(
            shown: ShownText(
                code: Array(block.lines.prefix(shownCount)), role: role.on(ground),
                grammar: block.language.flatMap(codeGrammar(of:)), ground: ground))
        if wraps {
            shown.padding(.horizontal, Space.inCard).padding(.vertical, Space.blocks)
        } else {
            ScrollView(.horizontal) {
                shown.padding(.horizontal, Space.inCard).padding(.vertical, Space.blocks)
            }
        }
    }

    /// Whether the lines show, so Wrap has something to wrap: always but
    /// for a diagram that is drawn and shown.
    private var showsLines: Bool {
        guard block.isDiagram, !showsCode, case .drawn = diagram else { return true }
        return false
    }

    /// How many lines show: all, or the first ones while folded.
    private var shownCount: Int {
        showsAll ? block.lines.count : block.foldedCount ?? block.lines.count
    }

    /// The words of the block's controls.
    private var control: TextRole {
        TextRole.codeControl.on(ground)
    }

    private var fill: Color {
        ground == .night ? Palette.night2 : Palette.side
    }

    private var edge: Color {
        ground == .night ? Palette.nline : Palette.line
    }
}

extension TextRole {
    /// The words of a code block's controls, quieter than the code.
    fileprivate static let codeControl = TextRole(.small, Palette.ink2, night: Palette.ntext2)
}

extension ShownText {
    /// Lines of code, each a paragraph of its own in the role, so a line
    /// that wraps sets its later parts indented under its start, coloured
    /// by the grammar of its language when the app carries one.
    @MainActor init(code lines: [[TextPiece]], role: TextRole, grammar: String?, ground: Ground) {
        let drawn = NSMutableAttributedString()
        for (number, line) in lines.enumerated() {
            if number > 0 {
                drawn.append(NSAttributedString(string: "\n", attributes: role.appKitAttributes))
            }
            drawn.append(ShownText(line, role: role).drawn)
        }
        let whole = NSRange(location: 0, length: drawn.length)
        if let lineStyle = role.appKitAttributes[.paragraphStyle] as? NSParagraphStyle,
            let indented = lineStyle.mutableCopy() as? NSMutableParagraphStyle
        {
            indented.headIndent = Space.inCard
            drawn.addAttribute(.paragraphStyle, value: indented, range: whole)
        }
        if let grammar { drawn.colourCode(grammar: grammar, ground: ground) }
        self.drawn = drawn
    }
}
