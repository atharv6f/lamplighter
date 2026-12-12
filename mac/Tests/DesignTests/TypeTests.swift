// The typefaces the app carries: each file loads, loading twice is no
// failure, and each text style draws its own typeface at its own weight and
// optical size rather than the system's. A page's title from a record is
// set in the same style as one in the app's words.

import CoreText
import Foundation
import Testing

@testable import Design

/// The value a font's variable axis was set to, or nil when it was not set.
private func axis(_ tag: UInt32, of font: CTFont) -> Double? {
    let values = CTFontCopyVariation(font) as? [NSNumber: NSNumber]
    return values?[NSNumber(value: tag)]?.doubleValue
}

private let wght: UInt32 = 0x7767_6874
private let opsz: UInt32 = 0x6F70_737A

@Test func everyCarriedTypefaceLoadsAndLoadingAgainIsNoFailure() {
    #expect(Typefaces.load() == [])
    #expect(Typefaces.load() == [])
}

@Test func eachTextStyleDrawsTheCarriedTypefaceAtItsWeight() throws {
    _ = Typefaces.load()
    let styles: [(TextStyle, family: String, weight: Double?)] = [
        (.ui(.size14, line: .line22), "Figtree", 400),
        (.ui(.size14, .medium, line: .line22), "Figtree", 500),
        (.ui(.size14, .semibold, line: .line22), "Figtree", 600),
        (.brand, "Newsreader", 500),
        (.drawerTitle, "Newsreader", 500),
        (.mono(.size13, line: .line20), "IBM Plex Mono", nil),
        (.mono(.size15, .medium, line: .line23), "IBM Plex Mono", nil),
    ]
    for (style, family, weight) in styles {
        let font = try #require(style.carriedFont(), "\(family) did not load")
        // A variable typeface's family name may carry its first face's name,
        // as "Figtree Light" does. The system's typefaces start with none of these.
        #expect((CTFontCopyFamilyName(font) as String).hasPrefix(family))
        #expect(axis(wght, of: font) == weight, "\(family)")
        #expect(CTFontGetSize(font) == style.size.rawValue)
    }
}

@Test func theMonoTypefacesTwoWeightsAreItsTwoFiles() throws {
    _ = Typefaces.load()
    let regular = try #require(TextStyle.mono(.size13, line: .line20).carriedFont())
    let medium = try #require(TextStyle.mono(.size13, .medium, line: .line20).carriedFont())
    #expect(CTFontCopyPostScriptName(regular) as String == "IBMPlexMono-Regular")
    #expect(CTFontCopyPostScriptName(medium) as String == "IBMPlexMono-Medium")
}

@Test func aHeadingsOpticalSizeIsItsTextSize() throws {
    _ = Typefaces.load()
    // Newsreader's own optical size is 18, so these two show the axis was set.
    let panel = try #require(TextStyle.drawerTitle.carriedFont())
    let greeting = try #require(TextStyle.greeting.carriedFont())
    #expect(axis(opsz, of: panel) == 21)
    #expect(axis(opsz, of: greeting) == 38)
}

@Test func aTitleFromARecordIsSetAsAPageTitleInTheAppsWords() {
    // A page titled with a record's text must look like one titled with
    // the app's own words.
    #expect(TextRole.pageTitle.style == .pageTitle)
    #expect(TextRole.pageTitle.colour == Palette.ink)
    #expect(TextRole.pageTitle.heading)
    #expect(!TextRole.pageTitle.oneLine)
}
