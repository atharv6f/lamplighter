// A reply's code block. A header names the language its fence wrote and
// holds Wrap and Copy, always shown rather than on hover, so they are found.
// Under it the lines are set in the mono: a long line scrolls sideways until
// Wrap wraps it, each wrapped part indented under the line's start, and a
// block past 24 lines folds to its first 16 until "Show all" is pressed.
// Copy always copies the whole block. The lines are coloured by what each
// part is when the app carries the grammar of the block's language.

import AppKit
import Core
import Design
import SwiftUI
import Words

/// A code block of a formatted reply, in the box the canvas draws it in.
struct CodeBlockView: View {
    let block: CodeBlock
    /// The role the lines are set in.
    let role: TextRole
    @Environment(\.ground) private var ground
    /// Whether long lines wrap, or scroll sideways.
    @State private var wraps = false
    /// Whether a folded block shows all its lines.
    @State private var showsAll = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            Rectangle().fill(edge).frame(height: 1)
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
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(fill))
        .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(edge))
        .clipShape(RoundedRectangle(cornerRadius: Radius.control))
    }

    /// The language, then Wrap and Copy.
    private var header: some View {
        HStack(spacing: Space.inControl) {
            if let language = block.language {
                RecordTextView(RecordText(language), role: TextRole.groupNote.on(ground))
            }
            Spacer(minLength: Space.related)
            Button {
                wraps.toggle()
            } label: {
                headerControl(wraps ? TextWords.unwrap : TextWords.wrap)
            }
            .buttonStyle(.press(.mark(radius: Radius.small)))
            CopyButton(text: { block.text }) { words in headerControl(words) }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .accessibilityLabel(Text(verbatim: TextWords.copyTheCode.text))
        }
        .padding(.leading, Space.inCard)
        .padding(.trailing, Space.inControl)
        .padding(.vertical, Space.inControl)
    }

    private func headerControl(_ words: AppWords) -> some View {
        Phrase(words, control)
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
