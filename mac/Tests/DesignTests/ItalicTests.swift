// Italic words are set in the typeface's own italic face where it has one,
// as SF Pro and SF Mono do, and slanted only where it has none.

import AppKit
import Foundation
import Testing

@testable import Design

private func italicized(_ style: TextStyle) -> NSAttributedString {
    NSAttributedString(string: "words", attributes: style.appKitAttributes(colour: Palette.ink))
        .italicized()
}

// Both ask on the main thread, as the app does: off it, macOS now and then gave
// a face that isn't italic.
@Test @MainActor func italicWordsAreSetInTheTypefacesItalicFace() throws {
    for style in [TextStyle.reading, .body, .body.semibold, .code] {
        let set = italicized(style)
        let font = try #require(set.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)
        #expect(font.fontDescriptor.symbolicTraits.contains(.italic), "\(style)")
        #expect(font.pointSize == style.size, "\(style)")
        #expect(set.attribute(.obliqueness, at: 0, effectiveRange: nil) == nil, "\(style)")
    }
}

@Test @MainActor func italicWordsKeepTheirWeight() throws {
    for style in [TextStyle.body, .body.semibold] {
        let upright = style.appKitFont().fontDescriptor
        let set = italicized(style)
        let font = try #require(set.attribute(.font, at: 0, effectiveRange: nil) as? NSFont)
        #expect(weight(of: font.fontDescriptor) == weight(of: upright), "\(style)")
    }
}

/// A descriptor's weight, from -1 to 1. A face with no weight trait is the
/// regular one, at 0: the italic of SF Pro's regular names none.
private func weight(of descriptor: NSFontDescriptor) -> CGFloat {
    let traits = descriptor.object(forKey: .traits) as? [NSFontDescriptor.TraitKey: Any]
    return traits?[.weight] as? CGFloat ?? 0
}
