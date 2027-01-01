// A run of a reply's running text set as one text, so a single drag selects
// across its paragraphs, headings, lists, quotes and rules, and a copy keeps
// their shape. Each block is a paragraph of the one text, its spacing and
// indents written in its paragraph style. What a block shows besides its
// words, a quote's bar, a rule's line and the tint behind inline code, is
// marked on its characters and drawn by the selectable view behind them.

import AppKit
import Core
import Design
import SwiftUI

/// What the selectable view draws behind the characters it marks.
final class DrawnBehind: NSObject {
    /// What is drawn.
    enum Kind {
        /// A bar down the left of a quote's lines.
        case quoteBar
        /// A line across the whole width, through the middle of its line.
        case rule
        /// A rounded tint behind inline code.
        case codeTint
    }

    let kind: Kind
    let colour: Color

    init(_ kind: Kind, colour: Color) {
        self.kind = kind
        self.colour = colour
    }

    /// Two marks of the same kind and colour are one run of attributes, so
    /// a tint goes on across a mark inside the code it is behind.
    override func isEqual(_ object: Any?) -> Bool {
        guard let other = object as? DrawnBehind else { return false }
        return kind == other.kind && colour == other.colour
    }

    override var hash: Int { kind.hashValue }
}

extension NSAttributedString.Key {
    /// Marks the characters something is drawn behind.
    static let drawnBehind = NSAttributedString.Key("drawnBehind")
    /// Marks a heading's characters, for VoiceOver's list of headings.
    static let replyHeading = NSAttributedString.Key("replyHeading")
}

extension NSAttributedString {
    /// Whether the text draws a rule, whose line runs across its whole width.
    var holdsARule: Bool {
        var found = false
        enumerateAttribute(.drawnBehind, in: NSRange(location: 0, length: length)) {
            value, _, stop in
            if (value as? DrawnBehind)?.kind == .rule {
                found = true
                stop.pointee = true
            }
        }
        return found
    }
}

extension ShownText {
    /// A run of running text, a block to a paragraph, in the reply's roles.
    init(run blocks: [TextBlock], roles: ReplyRoles, ground: Ground) {
        let drawn = NSMutableAttributedString()
        let markers = ReplyRunLook.markerWidths(of: blocks, role: roles.body)
        for (index, block) in blocks.enumerated() {
            let start = drawn.length
            drawn.append(ReplyRunLook.words(of: block, roles: roles, ground: ground))
            let next = blocks.indices.contains(index + 1) ? blocks[index + 1] : nil
            if let next {
                // A line feed ends the block's paragraph. It copies as a
                // blank line between blocks, as the reply's plain text
                // gives them, and as one line feed between a list's items.
                var ending = roles.body.appKitAttributes
                ending[.copiedAs] = CopiedAs(
                    ReplyRunLook.bothListItems(block, next) ? "\n" : "\n\n")
                drawn.append(NSAttributedString(string: "\n", attributes: ending))
            }
            let range = NSRange(location: start, length: drawn.length - start)
            let lines = ReplyRunLook.paragraphStyle(
                of: block, after: index > 0, before: next, marker: markers[index], roles: roles)
            drawn.addAttribute(.paragraphStyle, value: lines, range: range)
        }
        self.drawn = drawn
    }
}

/// How each block of a run is set.
private enum ReplyRunLook {
    /// A block's words. A paragraph's or a quote's lines are kept within
    /// its one paragraph by a line separator, which a copy gives as a line
    /// feed.
    static func words(of block: TextBlock, roles: ReplyRoles, ground: Ground) -> NSAttributedString
    {
        switch block {
        case .paragraph(let lines):
            return ShownText(lines: lines, role: roles.body, ground: ground).drawn
        case .heading(let size, let line):
            let role = roles.headings[min(max(size, 1), roles.headings.count) - 1]
            let words = NSMutableAttributedString(
                attributedString: ShownText(lines: [line], role: role, ground: ground).drawn)
            words.addAttribute(
                .replyHeading, value: true, range: NSRange(location: 0, length: words.length))
            return words
        case .listItem(let level, let marker, let line):
            let words = NSMutableAttributedString(
                attributedString: ShownText(lines: [line], role: roles.body, ground: ground).drawn)
            // The tab sets the words at the item's indent, and copies as a
            // space, as the reply's plain text gives it.
            var tab = roles.body.appKitAttributes
            tab[.copiedAs] = CopiedAs(" ")
            words.insert(NSAttributedString(string: "\t", attributes: tab), at: 0)
            // The marker copies led by the spaces of its item's level, which
            // is drawn as an indent.
            var lead = roles.body.appKitAttributes
            lead[.copiedAs] = CopiedAs(
                String(repeating: "    ", count: level - 1) + plainMarker(marker))
            words.insert(NSAttributedString(string: listMarker(marker), attributes: lead), at: 0)
            return words
        case .quote(let lines):
            let words = NSMutableAttributedString(
                attributedString: ShownText(lines: lines, role: roles.quote, ground: ground).drawn)
            words.addAttribute(
                .drawnBehind, value: DrawnBehind(.quoteBar, colour: lineColour(ground)),
                range: NSRange(location: 0, length: words.length))
            return words
        case .rule:
            // A space the line is drawn through, which a copy gives as the
            // rule's marks.
            var attributes = roles.body.appKitAttributes
            attributes[.drawnBehind] = DrawnBehind(.rule, colour: lineColour(ground))
            attributes[.copiedAs] = CopiedAs("---")
            return NSAttributedString(string: " ", attributes: attributes)
        case .code, .table:
            // A box of its own, never in a run.
            return NSAttributedString()
        }
    }

    /// A block's paragraph: its lines' height, its spacing from the next
    /// block, and a list item's or a quote's indent.
    static func paragraphStyle(
        of block: TextBlock, after: Bool, before next: TextBlock?, marker: CGFloat,
        roles: ReplyRoles
    ) -> NSParagraphStyle {
        let lines = paragraph(of: roleOf(block, roles: roles))
        lines.paragraphSpacing =
            roles.onWholeLines
            ? wholeLines(after: block, before: next, lineHeight: roles.body.lineHeight)
            : spacing(after: block, before: next)
        switch block {
        case .heading:
            // A heading stands further from what is above it than from what
            // it heads.
            lines.paragraphSpacingBefore = after && !roles.onWholeLines ? Space.related : 0
        case .listItem(let level, _, _):
            let indent = CGFloat(level - 1) * Space.cards
            lines.firstLineHeadIndent = indent
            lines.headIndent = indent + marker
            lines.tabStops = [NSTextTab(textAlignment: .left, location: indent + marker)]
            lines.defaultTabInterval = marker
        case .quote:
            lines.firstLineHeadIndent = quoteIndent
            lines.headIndent = quoteIndent
        case .paragraph, .rule, .code, .table:
            break
        }
        return lines
    }

    /// How wide a quote's bar is drawn.
    static let barWidth: CGFloat = 2

    /// Where a quote's words start: past its bar and the space after it.
    static let quoteIndent = barWidth + Space.blocks

    /// The room the marker of each block's list takes. Each list has its own,
    /// so one that starts further down moves none above it.
    static func markerWidths(of blocks: [TextBlock], role: TextRole) -> [CGFloat] {
        var widths: [CGFloat] = []
        while widths.count < blocks.count {
            let list = blocks[widths.count...].prefix {
                if case .listItem = $0 { true } else { false }
            }
            let width = list.isEmpty ? 0 : markerWidth(of: Array(list), role: role)
            widths += Array(repeating: width, count: max(list.count, 1))
        }
        return widths
    }

    /// The room a list's marker takes before the words: room for the widest
    /// of its markers and a gap after it, and never less than a bullet's.
    private static func markerWidth(of blocks: [TextBlock], role: TextRole) -> CGFloat {
        let widest =
            blocks.compactMap { block -> CGFloat? in
                guard case .listItem(_, let marker, _) = block else { return nil }
                let words = NSAttributedString(
                    string: listMarker(marker), attributes: role.appKitAttributes)
                return ceil(words.size().width)
            }.max() ?? 0
        return max(Space.cards, widest + Space.related)
    }

    private static func spacing(after block: TextBlock, before next: TextBlock?) -> CGFloat {
        guard let next else { return 0 }
        if case .heading = block { return Space.inControl }
        return bothListItems(block, next) ? Space.inControl : Space.blocks
    }

    /// The space after a block of a text on whole lines: an empty line, or
    /// none under a heading and between the items of a list.
    private static func wholeLines(
        after block: TextBlock, before next: TextBlock?, lineHeight: CGFloat
    ) -> CGFloat {
        guard let next else { return 0 }
        if case .heading = block { return 0 }
        return bothListItems(block, next) ? 0 : lineHeight
    }

    /// Whether two blocks are items of a list, one after the other.
    static func bothListItems(_ block: TextBlock, _ next: TextBlock) -> Bool {
        if case .listItem = block, case .listItem = next { return true }
        return false
    }

    private static func roleOf(_ block: TextBlock, roles: ReplyRoles) -> TextRole {
        switch block {
        case .heading(let size, _): roles.headings[min(max(size, 1), roles.headings.count) - 1]
        case .quote: roles.quote
        default: roles.body
        }
    }

    /// The role's own paragraph, its lines' height, to change.
    private static func paragraph(of role: TextRole) -> NSMutableParagraphStyle {
        let own = role.appKitAttributes[.paragraphStyle] as? NSParagraphStyle
        return (own?.mutableCopy() as? NSMutableParagraphStyle) ?? NSMutableParagraphStyle()
    }

    private static func lineColour(_ ground: Ground) -> Color {
        ground == .night ? Palette.nline : Palette.line2
    }
}

extension SelectableTextView {
    /// Draws what the text marks to draw behind its words, before the words.
    func drawBehindWords() {
        guard let storage = textStorage, let layout = layoutManager, let container = textContainer
        else { return }
        let whole = NSRange(location: 0, length: storage.length)
        let origin = textContainerOrigin
        storage.enumerateAttribute(.drawnBehind, in: whole) { value, range, _ in
            guard let behind = value as? DrawnBehind else { return }
            let glyphs = layout.glyphRange(forCharacterRange: range, actualCharacterRange: nil)
            Palette.setAppKitFill(behind.colour)
            switch behind.kind {
            // A line's used part leaves out the spacing around its paragraph.
            case .quoteBar:
                let first = layout.lineFragmentUsedRect(
                    forGlyphAt: glyphs.location, effectiveRange: nil)
                let last = layout.lineFragmentUsedRect(
                    forGlyphAt: NSMaxRange(glyphs) - 1, effectiveRange: nil)
                NSRect(
                    x: origin.x, y: origin.y + first.minY, width: ReplyRunLook.barWidth,
                    height: last.maxY - first.minY
                )
                .fill()
            case .rule:
                let line = layout.lineFragmentUsedRect(
                    forGlyphAt: glyphs.location, effectiveRange: nil)
                NSRect(
                    x: origin.x, y: (origin.y + line.midY).rounded(.down), width: bounds.width,
                    height: 1
                )
                .fill()
            case .codeTint:
                layout.enumerateEnclosingRects(
                    forGlyphRange: glyphs,
                    withinSelectedGlyphRange: NSRange(location: NSNotFound, length: 0),
                    in: container
                ) { rect, _ in
                    let line = layout.lineFragmentUsedRect(
                        forGlyphAt: layout.glyphIndex(
                            for: NSPoint(x: rect.midX, y: rect.midY), in: container),
                        effectiveRange: nil)
                    let tint = rect.intersection(line).insetBy(dx: -2, dy: 2)
                        .offsetBy(dx: origin.x, dy: origin.y)
                    NSBezierPath(roundedRect: tint, xRadius: Radius.small, yRadius: Radius.small)
                        .fill()
                }
            }
        }
    }

    /// The ranges of the text's headings, in order.
    var headingRanges: [NSRange] {
        guard let storage = textStorage else { return [] }
        var ranges: [NSRange] = []
        storage.enumerateAttribute(
            .replyHeading, in: NSRange(location: 0, length: storage.length)
        ) { value, range, _ in
            if value != nil { ranges.append(range) }
        }
        return ranges
    }
}

/// VoiceOver's list of a text's headings, so a reader can move from one to
/// the next as they could when each heading was a view of its own.
// AppKit asks on the main thread, as it asks every accessibility question,
// so the conformance is isolated to it.
@MainActor
final class HeadingRotor: NSObject, @MainActor NSAccessibilityCustomRotorItemSearchDelegate {
    weak var view: SelectableTextView?

    init(view: SelectableTextView) {
        self.view = view
    }

    /// The heading after or before the one VoiceOver is on.
    func rotor(
        _ rotor: NSAccessibilityCustomRotor,
        resultFor searchParameters: NSAccessibilityCustomRotor.SearchParameters
    ) -> NSAccessibilityCustomRotor.ItemResult? {
        guard let view else { return nil }
        let headings = view.headingRanges
        let current = searchParameters.currentItem?.targetRange.location
        let found: NSRange?
        switch searchParameters.searchDirection {
        case .next:
            found = headings.first { $0.location > (current ?? -1) }
        case .previous:
            found = headings.last { $0.location < (current ?? Int.max) }
        @unknown default:
            found = nil
        }
        guard let found, let storage = view.textStorage else { return nil }
        let result = NSAccessibilityCustomRotor.ItemResult(targetElement: view)
        result.targetRange = found
        result.customLabel = storage.attributedSubstring(from: found).string
        return result
    }
}
