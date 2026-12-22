// The canvas's text roles and marks as AppKit's text attributes, for the one
// text view that can be selected. That view is AppKit's, so a message's words
// can be selected and copied with a menu that holds "Copy" and nothing else.
// The screens build its text from these, so a colour or a size is still named
// only here. A mark is how a text shows a character a reader cannot see, or a
// host's characters outside plain ASCII.

import AppKit
import CoreText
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
    /// The same text in the italic face of each of its typefaces, as a
    /// formatted reply's italic words are set. SF Pro and SF Mono have true
    /// italics. A typeface with no italic face, as Newsreader's carried
    /// regular is, is slanted instead, so the words still read as italic.
    public func italicized() -> NSAttributedString {
        let changed = NSMutableAttributedString(attributedString: self)
        let whole = NSRange(location: 0, length: length)
        enumerateAttribute(.font, in: whole) { value, range, _ in
            guard let font = value as? NSFont else { return }
            if let italic = Self.italicFace(of: font) {
                changed.addAttribute(.font, value: italic, range: range)
            } else {
                changed.addAttribute(.obliqueness, value: Self.slant, range: range)
            }
        }
        return changed
    }

    /// The typeface's own italic at the same size, if it has one.
    private static func italicFace(of font: NSFont) -> NSFont? {
        let traits = font.fontDescriptor.symbolicTraits.union(.italic)
        let described = font.fontDescriptor.withSymbolicTraits(traits)
        guard let italic = NSFont(descriptor: described, size: font.pointSize),
            italic.fontDescriptor.symbolicTraits.contains(.italic)
        else { return nil }
        return italic
    }

    /// How far a slant leans, as AppKit measures it.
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

/// The mark on words a search found, where the page they open shows them:
/// the amber of the mark for a hidden character, over the text's own
/// typeface, so it reads on a day page and on a private chat's night page.
public enum FoundMark {
    /// The mark as AppKit's text attributes, laid over the text's own.
    public static var appKitAttributes: [NSAttributedString.Key: Any] {
        [
            .foregroundColor: Palette.forAppKit(TextMark.ink),
            .backgroundColor: Palette.forAppKit(TextMark.fill),
        ]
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

extension Palette {
    /// Makes a canvas colour the fill of AppKit's next drawing, for what the
    /// selectable text draws behind its words.
    public static func setAppKitFill(_ colour: Color) {
        forAppKit(colour).setFill()
    }
}

extension NSMutableAttributedString {
    /// Draws a part of the text in a canvas colour, as coloured code is.
    public func setColour(_ colour: Color, in range: NSRange) {
        addAttribute(.foregroundColor, value: Palette.forAppKit(colour), range: range)
    }
}

extension NSMutableAttributedString {
    /// Sets every digit at one width, so the figures of a column stand
    /// under each other.
    public func useEvenFigures() {
        // Asked for both ways a font names it: by the Mac's feature type, and
        // by the OpenType feature "tnum", which some faces answer to alone.
        let even: [[NSFontDescriptor.FeatureKey: Any]] = [
            [.typeIdentifier: kNumberSpacingType, .selectorIdentifier: kMonospacedNumbersSelector],
            [
                NSFontDescriptor.FeatureKey(rawValue: kCTFontOpenTypeFeatureTag as String): "tnum",
                NSFontDescriptor.FeatureKey(rawValue: kCTFontOpenTypeFeatureValue as String): 1,
            ],
        ]
        enumerateAttribute(.font, in: NSRange(location: 0, length: length)) { value, range, _ in
            guard let font = value as? NSFont else { return }
            let descriptor = font.fontDescriptor.addingAttributes([.featureSettings: even])
            addAttribute(
                .font, value: NSFont(descriptor: descriptor, size: font.pointSize) ?? font,
                range: range)
        }
    }
}

/// How a reply's link words look: in their own colour, with a quiet line
/// under them, and the pointing hand over them.
public enum LinkLook {
    /// The look as AppKit's attributes for the links of a text view, on a
    /// ground.
    public static func appKitAttributes(on ground: Ground) -> [NSAttributedString.Key: Any] {
        let line = ground == .night ? Palette.ntext2 : Palette.teal.opacity(0.45)
        return [
            .underlineStyle: NSUnderlineStyle.single.rawValue,
            .underlineColor: Palette.forAppKit(line),
            .cursor: NSCursor.pointingHand,
        ]
    }
}
