// The canvas's text roles and marks as AppKit's text attributes, for the one
// text view that can be selected. That view is AppKit's, so a message's words
// can be selected and copied with a menu that holds "Copy" and nothing else.
// The screens build its text from these, so a colour or a size is still named
// only here. A mark is how a text shows a character a reader cannot see, or a
// host's characters outside plain ASCII.

import AppKit
import SwiftUI

extension TextRole {
    /// The same role in the code's typeface, on the same line height: how an
    /// id, a value this app does not know and a host are set.
    public var inMono: TextRole {
        TextRole(style.inMono, colour, oneLine: oneLine, heading: heading)
    }

    /// The role as AppKit's text attributes.
    public var appKitAttributes: [NSAttributedString.Key: Any] {
        style.appKitAttributes(colour: colour)
    }
}

extension TextRole {
    /// The same role in semibold, as a formatted reply's bold words are set.
    public var heavier: TextRole {
        TextRole(
            style.semibold, colour, night: nightColour, oneLine: oneLine, heading: heading)
    }
}

extension NSAttributedString {
    /// The same text slanted, as a formatted reply's italic words are set.
    /// The carried typefaces have no italic face, so the slant is drawn.
    public func slanted() -> NSAttributedString {
        let changed = NSMutableAttributedString(attributedString: self)
        changed.addAttribute(
            .obliqueness, value: Self.slant, range: NSRange(location: 0, length: length))
        return changed
    }

    /// How far the slant leans, as AppKit measures it.
    private static let slant = 0.16
}

/// The look of a mark inside a text: a small amber box around the name of a
/// character a reader cannot see, or around a host's characters outside
/// plain ASCII, so a look-alike letter stands out.
public enum TextMark {
    /// The mark's text style, as the canvas's mark for a hidden character.
    static let style = TextStyle.small.inMono

    /// The mark's typeface, for SwiftUI's text.
    public static var font: Font { style.font }

    /// The mark's ink.
    public static let ink = Palette.amberInk

    /// The mark's fill.
    public static let fill = Palette.amberBg

    /// The mark as AppKit's text attributes.
    public static var appKitAttributes: [NSAttributedString.Key: Any] {
        var attributes = style.appKitAttributes(colour: ink)
        attributes[.backgroundColor] = Palette.forAppKit(fill)
        return attributes
    }
}

extension TextStyle {
    /// The style in a colour, as AppKit's text attributes. A tracking is
    /// written only where the style has one: AppKit reads a `kern` of 0 as
    /// "no kerning at all", which would set every pair of letters apart
    /// the typeface did not mean.
    func appKitAttributes(colour: Color) -> [NSAttributedString.Key: Any] {
        let lines = NSMutableParagraphStyle()
        lines.minimumLineHeight = lineHeight
        lines.maximumLineHeight = lineHeight
        var attributes: [NSAttributedString.Key: Any] = [
            .font: appKitFont(),
            .foregroundColor: Palette.forAppKit(colour),
            .paragraphStyle: lines,
        ]
        if tracking != 0 {
            attributes[.kern] = tracking * size
        }
        return attributes
    }
}
