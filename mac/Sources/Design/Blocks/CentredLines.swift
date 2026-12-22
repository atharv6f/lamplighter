// Centres each line's words in the line's height, as the canvas does. A text
// style sets its lines further apart than its typeface asks. AppKit puts all
// of that room above the words, so a reply sat low in its line, too close to
// what is under it. SwiftUI, given an exact line height, puts the baseline the
// font's size below the line's top. For most of the app's words that is within
// a point of the middle, but not for code or for the longest text, so those
// are moved where they stand beside words drawn with AppKit.

import AppKit
import SwiftUI

/// What a text view's layout manager asks where each line's words stand. The
/// layout manager holds it weakly, so the view that sets it keeps it.
public final class CentredLines: NSObject, NSLayoutManagerDelegate {
    /// Lifts the line's words by half of the room its style adds.
    public func layoutManager(
        _ layoutManager: NSLayoutManager,
        shouldSetLineFragmentRect lineFragmentRect: UnsafeMutablePointer<NSRect>,
        lineFragmentUsedRect: UnsafeMutablePointer<NSRect>,
        baselineOffset: UnsafeMutablePointer<CGFloat>, in textContainer: NSTextContainer,
        forGlyphRange glyphRange: NSRange
    ) -> Bool {
        guard let text = layoutManager.textStorage else { return false }
        let line = layoutManager.characterRange(
            forGlyphRange: glyphRange, actualGlyphRange: nil)
        guard line.length > 0,
            let paragraph = text.attribute(
                .paragraphStyle, at: line.location, effectiveRange: nil) as? NSParagraphStyle
        else { return false }
        // The tallest typeface in the line sets where all its words stand,
        // so code inside a sentence keeps the sentence's baseline.
        var tallest: CGFloat = 0
        text.enumerateAttribute(.font, in: line) { value, _, _ in
            guard let font = value as? NSFont else { return }
            tallest = max(tallest, layoutManager.defaultLineHeight(for: font))
        }
        // The style's height and not the rectangle's, which also holds the
        // space between paragraphs.
        let added = paragraph.minimumLineHeight - tallest
        guard added > 0 else { return false }
        baselineOffset.pointee -= added / 2
        return true
    }
}

extension TextStyle {
    /// Where the baseline stands when the words are in the middle of their
    /// line, in points from the line's top.
    var middleBaseline: CGFloat {
        let font = appKitFont()
        return (lineHeight + font.ascender + font.descender) / 2
    }
}

extension View {
    /// Moves a SwiftUI text set in one style level with a line of the centred
    /// text views in another, or into the middle of its own line. For a text
    /// alone, never for what holds one, which would move its text twice. The
    /// two paddings cancel, so the view keeps its height.
    public func level(_ own: TextStyle, with beside: TextStyle) -> some View {
        modifier(LevelWords(shift: beside.middleBaseline - own.size))
    }
}

private struct LevelWords: ViewModifier {
    let shift: CGFloat
    @Environment(\.textScale) private var scale

    func body(content: Content) -> some View {
        // Whole points: a part of one can make the view a point taller.
        let down = (shift * scale).rounded()
        content.padding(.top, down).padding(.bottom, -down)
    }
}
