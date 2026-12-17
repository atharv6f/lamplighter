// The canvas's text roles and marks as AppKit's text attributes, for the one
// text view that can be selected. That view is AppKit's, so a message's words
// can be selected and copied with a menu that holds "Copy" and nothing else.
// The screens build its text from these, so a colour or a size is still named
// only here. A mark is how a text shows a character a reader cannot see, or a
// host's characters outside plain ASCII.

import AppKit
import SwiftUI

extension TextRole {
    /// The same role in the mono typeface, at the same size and line height:
    /// how an id, a value this app does not know and a host are set.
    public var inMono: TextRole {
        TextRole(
            .mono(style.size, line: style.lineHeight), colour, oneLine: oneLine, heading: heading)
    }

    /// The role as AppKit's text attributes.
    public var appKitAttributes: [NSAttributedString.Key: Any] {
        style.appKitAttributes(colour: colour)
    }
}

extension TextRole {
    /// The same role in the heavier weight of its typeface, as a formatted
    /// reply's bold words are set: semibold for the interface's typeface,
    /// medium for the mono.
    public var heavier: TextRole {
        let weight: Weight = style.family == .mono ? .medium : .semibold
        return TextRole(
            TextStyle(
                family: style.family, weight: weight, size: style.size,
                lineHeight: style.lineHeight, tracking: style.tracking),
            colour, night: nightColour, oneLine: oneLine, heading: heading)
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
    static let style = TextStyle.mono(.size12, line: .line18)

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
    /// The style's face as AppKit's font: the carried typeface when it loaded,
    /// the system's of the same kind otherwise.
    var appKitFont: NSFont {
        if let carried = carriedFont() { return carried as NSFont }
        switch family {
        case .mono: return .monospacedSystemFont(ofSize: size.rawValue, weight: weight.appKit)
        case .ui, .head: return .systemFont(ofSize: size.rawValue, weight: weight.appKit)
        }
    }

    /// The style in a colour, as AppKit's text attributes.
    func appKitAttributes(colour: Color) -> [NSAttributedString.Key: Any] {
        let lines = NSMutableParagraphStyle()
        lines.minimumLineHeight = lineHeight.rawValue
        lines.maximumLineHeight = lineHeight.rawValue
        return [
            .font: appKitFont,
            .foregroundColor: Palette.forAppKit(colour),
            .paragraphStyle: lines,
            .kern: tracking.rawValue * size.rawValue,
        ]
    }
}

extension Weight {
    /// The weight as AppKit names it.
    fileprivate var appKit: NSFont.Weight {
        switch self {
        case .regular: .regular
        case .medium: .medium
        case .semibold: .semibold
        }
    }
}
