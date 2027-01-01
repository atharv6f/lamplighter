// Text is dark enough on its ground to read: every text colour on every
// ground, and each pair the ask card draws, meets the 4.5 to 1 contrast that
// WCAG 2.2 asks of text under 18 points. The UI test's audit leaves contrast to this check, since
// the audit judges contrast from the drawn pixels and misreads small text.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// The relative luminance of a colour, as WCAG 2.2 defines it.
private func luminance(_ color: Color) throws -> Double {
    let srgb = try #require(NSColor(color).usingColorSpace(.sRGB))
    func linear(_ channel: CGFloat) -> Double {
        let value = Double(channel)
        return value <= 0.04045 ? value / 12.92 : pow((value + 0.055) / 1.055, 2.4)
    }
    return 0.2126 * linear(srgb.redComponent) + 0.7152 * linear(srgb.greenComponent)
        + 0.0722 * linear(srgb.blueComponent)
}

/// How many times brighter the lighter colour is, each with a little light
/// added, as WCAG 2.2 measures contrast.
private func contrast(_ text: Color, on ground: Color) throws -> Double {
    let (one, two) = (try luminance(text), try luminance(ground))
    return (max(one, two) + 0.05) / (min(one, two) + 0.05)
}

@Test @MainActor func theAskCardsTextCanBeRead() throws {
    // Every line of the card sits on the card's ground.
    let ground = Palette.sheet
    #expect(try contrast(TextRole.askTitle.colour, on: ground) >= 4.5, "the title")
    #expect(try contrast(TextRole.askWhy.colour, on: ground) >= 4.5, "the lines after it")
    for kind in [ButtonKind.ink, .line, .remove, .delete] {
        let colours = CanvasButtonStyle(kind).kindColours
        #expect(try contrast(colours.words, on: colours.ground) >= 4.5, "the \(kind) control")
    }
    // One with words alone has the ground it stands on: a card, or a message
    // that is being changed.
    let soft = CanvasButtonStyle(.soft).kindColours.words
    #expect(try contrast(soft, on: ground) >= 4.5, "words alone on a card")
    #expect(try contrast(soft, on: Palette.bubble) >= 4.5, "words alone on a message")
}

@Test @MainActor func theSetUpsTextCanBeRead() throws {
    for words in [StreetPalette.ink, StreetPalette.ink2] {
        #expect(try contrast(words, on: StreetPalette.speech) >= 4.5)
    }
    for kind in [StreetButtonKind.main, .other, .plain] {
        let button = StreetButtonStyle(kind)
        #expect(try contrast(button.words, on: button.ground) >= 4.5, "the \(kind) button")
    }
}

@Test @MainActor func aStampsLetterCanBeRead() throws {
    for (place, ground) in Palette.stamps.enumerated() {
        #expect(try contrast(Palette.white, on: ground) >= 4.5, "stamp \(place)")
    }
}

/// The colour as drawn in an appearance.
@MainActor private func drawn(_ color: Color, in name: NSAppearance.Name) throws -> Color {
    let appearance = try #require(NSAppearance(named: name))
    var resolved: NSColor?
    appearance.performAsCurrentDrawingAppearance {
        resolved = NSColor(color).usingColorSpace(.sRGB)
    }
    return Color(nsColor: try #require(resolved))
}

@Test @MainActor func increaseContrastDeepensQuietTextAndBorders() throws {
    // A colour as AppKit draws it in the light appearance's higher-contrast
    // form, which only the Mac's own setting gives: an app cannot ask for it.
    func deeper(_ colour: Deepened) -> Color {
        Palette.rgb(colour.value(in: .accessibilityHighContrastAqua))
    }
    // Quiet text reaches 7 to 1, and a border or a rule 3 to 1, as WCAG 2.2
    // asks of enhanced text contrast and of the parts of a control.
    for text in [Deepen.ink2, Deepen.ink3] {
        #expect(try contrast(deeper(text), on: Palette.bg) >= 7)
    }
    for border in [Deepen.line, Deepen.line2, Deepen.soft, Deepen.failLine] {
        #expect(try contrast(deeper(border), on: Palette.bg) >= 3)
    }
    // On the dark ground of a private chat, the same.
    #expect(try contrast(deeper(Deepen.ntext2), on: Palette.night) >= 7)
    #expect(try contrast(deeper(Deepen.nline), on: Palette.night) >= 3)
    // In the plain light appearance, or none matched, the canvas's own stay.
    #expect(Deepen.line.value(in: .aqua) == Deepen.line.canvas)
    #expect(Deepen.line.value(in: nil) == Deepen.line.canvas)
    #expect(try contrast(try drawn(Palette.line, in: .aqua), on: Palette.bg) < 1.5)
}

@Test func everyTextColourCanBeReadOnEveryGround() throws {
    // Each colour text is drawn in, on each ground a page, a card, a row or
    // a band can have, meets the 4.5 to 1 that small text needs. The
    // quietest grey fell under it on three grounds before it was darkened.
    let texts: [(String, Color)] = [
        ("ink", Palette.ink), ("ink2", Palette.ink2), ("ink3", Palette.ink3),
        ("teal", Palette.teal), ("fail", Palette.fail), ("amberInk", Palette.amberInk),
        ("failInk", Palette.failInk),
    ]
    let grounds: [(String, Color)] = [
        ("bg", Palette.bg), ("sheet", Palette.sheet), ("side", Palette.side),
        ("fill", Palette.fill),
        ("hover", Palette.hover), ("picked", Palette.picked), ("bubble", Palette.bubble),
        ("amberBg", Palette.amberBg), ("failBg", Palette.failBg),
        ("rowTint", Palette.rowTint), ("addedBg", Palette.addedBg),
    ]
    for (textName, text) in texts {
        for (groundName, ground) in grounds {
            #expect(try contrast(text, on: ground) >= 4.5, "\(textName) on \(groundName)")
        }
    }
    // The dark ground of a private chat or a shown secret.
    for (textName, text) in [("ntext", Palette.ntext), ("ntext2", Palette.ntext2)] {
        for (groundName, ground) in [
            ("night", Palette.night), ("night2", Palette.night2), ("nrowTint", Palette.nrowTint),
        ] {
            #expect(try contrast(text, on: ground) >= 4.5, "\(textName) on \(groundName)")
        }
    }
}

@Test func codeColoursCanBeReadOnACodeBlock() throws {
    // A code block's ground is the side's colour, and night2 in a private
    // chat. A comment is drawn in the quietest grey of each, already checked
    // above.
    let day = [
        Palette.codeKeyword, Palette.codeTitle, Palette.codeType, Palette.codeString,
        Palette.codeNumber, Palette.codeRemoved,
    ]
    for (number, colour) in day.enumerated() {
        #expect(try contrast(colour, on: Palette.side) >= 4.5, "day colour \(number)")
    }
    let night = [
        Palette.ncodeKeyword, Palette.ncodeTitle, Palette.ncodeType, Palette.ncodeString,
        Palette.ncodeNumber, Palette.ncodeRemoved,
    ]
    for (number, colour) in night.enumerated() {
        #expect(try contrast(colour, on: Palette.night2) >= 4.5, "night colour \(number)")
    }
}

@Test func everyTilesMarkStandsOutFromItsGround() throws {
    // A mark that is not text needs 3 to 1.
    for tint in TileTint.allCases {
        let (ground, mark) = tint.colours
        #expect(try contrast(mark, on: ground) >= 3, "\(tint)")
    }
}
