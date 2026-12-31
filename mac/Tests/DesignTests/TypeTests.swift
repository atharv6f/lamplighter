// The app's type: Newsreader loads, and loading twice is no failure; words are
// set in SF Pro and code in SF Mono; the nine styles and the app's name hold
// eight sizes and two weights; Newsreader's optical size follows its size. A
// page's title from a record is set in the same style as one in the app's
// words.

import AppKit
import CoreText
import Foundation
import Testing

@testable import Design

/// The value a font's variable axis was set to, or nil when it was not set.
private func axis(_ tag: UInt32, of font: CTFont) -> Double? {
    let values = CTFontCopyVariation(font) as? [NSNumber: NSNumber]
    return values?[NSNumber(value: tag)]?.doubleValue
}

private let opsz: UInt32 = 0x6F70_737A

@Test func newsreaderLoadsAndLoadingAgainIsNoFailure() {
    #expect(Typefaces.load() == [])
    #expect(Typefaces.load() == [])
}

// On the main thread, as the app asks for its fonts: off it, macOS now and then
// gave another font.
@Test @MainActor func wordsAreSetInTheMacsTypefaceAndCodeInItsMono() {
    let system = NSFont.systemFont(ofSize: 13).familyName
    // By the font's own name: once in some thirty runs macOS gave no family
    // name for this font.
    let mono = NSFont.monospacedSystemFont(ofSize: 13, weight: .regular).fontName
    for style in [TextStyle.heading, .reading, .body, .small, .body.semibold] {
        #expect(style.appKitFont().familyName == system, "\(style)")
    }
    #expect(TextStyle.code.appKitFont().fontName == mono)
    #expect(TextStyle.body.inMono.appKitFont().fontName == mono)
}

@Test func theTitlesAreSetInNewsreader() throws {
    _ = Typefaces.load()
    for style in [TextStyle.greeting, .pageTitle, .title, .brand] {
        let font = try #require(style.carriedFont(), "Newsreader did not load")
        #expect((CTFontCopyFamilyName(font) as String).hasPrefix("Newsreader"))
        #expect(style.appKitFont().familyName?.hasPrefix("Newsreader") == true)
    }
    // Only a title's style is set in it.
    #expect(TextStyle.reading.carriedFont() == nil)
}

@Test func theStylesHoldEightSizesAndTwoWeights() {
    #expect(Set(TextStyle.all.map(\.size)) == [38, 31, 20, 19, 16, 15, 13, 12])
    #expect(Set(TextStyle.all.map(\.weight)) == [.regular, .semibold])
    // A semibold style keeps its size and its line.
    #expect(TextStyle.body.semibold.size == TextStyle.body.size)
    #expect(TextStyle.body.semibold.lineHeight == TextStyle.body.lineHeight)
    #expect(TextStyle.body.semibold.weight == .semibold)
}

@Test func codeInsideWordsIsAStepSmallerAndNeverUnderTheSmallest() {
    #expect(TextStyle.reading.inMono.size == 14)
    #expect(TextStyle.reading.inMono.lineHeight == TextStyle.reading.lineHeight)
    #expect(TextStyle.body.inMono.size == 12)
    #expect(TextStyle.small.inMono.size == 12)
}

@Test func aTitlesOpticalSizeIsItsTextSize() throws {
    _ = Typefaces.load()
    // Newsreader's own optical size is 18, so these two show the axis was set.
    let page = try #require(TextStyle.pageTitle.carriedFont())
    let greeting = try #require(TextStyle.greeting.carriedFont())
    #expect(axis(opsz, of: page) == 31)
    #expect(axis(opsz, of: greeting) == 38)
}

@Test func aStyleWithNoTrackingLeavesTheTypefacesKerningOn() {
    // AppKit reads a kern of 0 as kerning switched off.
    #expect(TextStyle.reading.appKitAttributes(colour: Palette.ink)[.kern] == nil)
    #expect(TextStyle.pageTitle.appKitAttributes(colour: Palette.ink)[.kern] != nil)
}

@Test func aTitleFromARecordIsSetAsAPageTitleInTheAppsWords() {
    // A page titled with a record's text must look like one titled with
    // the app's own words.
    #expect(TextRole.pageTitle.style == .pageTitle)
    #expect(TextRole.pageTitle.colour == Palette.ink)
    #expect(TextRole.pageTitle.heading)
    #expect(!TextRole.pageTitle.oneLine)
}
