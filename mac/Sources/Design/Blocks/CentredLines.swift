// Centres each line's words in the line's height, in the text views drawn
// with AppKit. A text style sets its lines further apart than its typeface
// asks, and AppKit puts all of that room above the words, while SwiftUI and
// the canvas put half above and half below. Without this, a reply sits low in
// its line: below the words beside it, and too close to what is under it.

import AppKit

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
