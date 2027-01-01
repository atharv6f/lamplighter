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

/// The two looks the app draws in.
private let bothLooks: [NSAppearance.Name] = [.aqua, .darkAqua]

/// The colour as drawn in an appearance.
@MainActor private func drawn(_ color: Color, in name: NSAppearance.Name) throws -> Color {
    let appearance = try #require(NSAppearance(named: name))
    var resolved: NSColor?
    appearance.performAsCurrentDrawingAppearance {
        resolved = NSColor(color).usingColorSpace(.sRGB)
    }
    return Color(nsColor: try #require(resolved))
}

/// Checks two colours as each look draws them.
@MainActor private func expectContrast(
    _ text: Color, on ground: Color, atLeast least: Double, _ what: String
) throws {
    for look in bothLooks {
        #expect(
            try contrast(try drawn(text, in: look), on: try drawn(ground, in: look)) >= least,
            "\(what), \(look.rawValue)")
    }
}

@Test @MainActor func theAskCardsTextCanBeRead() throws {
    // Every line of the card sits on the card's ground.
    let ground = Palette.sheet
    try expectContrast(TextRole.askTitle.colour, on: ground, atLeast: 4.5, "the title")
    try expectContrast(TextRole.askWhy.colour, on: ground, atLeast: 4.5, "the lines after it")
    for kind in [ButtonKind.ink, .line, .remove] {
        let colours = CanvasButtonStyle(kind).kindColours
        try expectContrast(colours.words, on: colours.ground, atLeast: 4.5, "the \(kind) control")
    }
    // One with words alone has the ground it stands on: a card, or a message
    // that is being changed.
    let soft = CanvasButtonStyle(.soft).kindColours.words
    try expectContrast(soft, on: ground, atLeast: 4.5, "words alone on a card")
    try expectContrast(soft, on: Palette.bubble, atLeast: 4.5, "words alone on a message")
}

@Test @MainActor func whatStandsOnAStrongControlCanBeRead() throws {
    for (name, ground) in [("teal", Palette.teal), ("ink", Palette.ink)] {
        try expectContrast(Palette.onStrong, on: ground, atLeast: 4.5, name)
    }
    try expectContrast(Palette.ink, on: Palette.segment, atLeast: 4.5, "the choice made")
}

@Test @MainActor func theSetUpsTextCanBeRead() throws {
    for words in [StreetPalette.ink, StreetPalette.ink2] {
        try expectContrast(words, on: StreetPalette.speech, atLeast: 4.5, "what he says")
    }
    for kind in [StreetButtonKind.main, .other, .plain] {
        let button = StreetButtonStyle(kind)
        try expectContrast(button.words, on: button.ground, atLeast: 4.5, "the \(kind) button")
    }
}

@Test @MainActor func aStampsLetterCanBeRead() throws {
    for (place, ground) in Palette.stamps.enumerated() {
        try expectContrast(Palette.white, on: ground, atLeast: 4.5, "stamp \(place)")
    }
}

@Test @MainActor func increaseContrastStrengthensQuietTextAndBorders() throws {
    // Only the Mac's own setting gives a look's higher-contrast form: an app
    // cannot ask for it, so the values are read as AppKit would pick them.
    let looks: [(plain: NSAppearance.Name, stronger: NSAppearance.Name)] = [
        (.aqua, .accessibilityHighContrastAqua), (.darkAqua, .accessibilityHighContrastDarkAqua),
    ]
    for look in looks {
        func stronger(_ tone: Tone) -> Color { Palette.rgb(tone.value(in: look.stronger)) }
        let page = try drawn(Palette.bg, in: look.plain)
        let night = try drawn(Palette.night, in: look.plain)
        // Quiet text reaches 7 to 1, and a border or a rule 3 to 1, as WCAG
        // 2.2 asks of enhanced text contrast and of the parts of a control.
        for text in [Tones.ink2, Tones.ink3] {
            #expect(try contrast(stronger(text), on: page) >= 7)
        }
        for border in [Tones.line, Tones.line2, Tones.soft, Tones.failLine] {
            #expect(try contrast(stronger(border), on: page) >= 3)
        }
        #expect(try contrast(stronger(Tones.ntext2), on: night) >= 7)
        #expect(try contrast(stronger(Tones.nline), on: night) >= 3)
        // Without it a rule stays as quiet as the canvas draws it.
        #expect(try contrast(try drawn(Palette.line, in: look.plain), on: page) < 1.5)
    }
    #expect(Tones.line.value(in: nil) == Tones.line.light)
}

@Test @MainActor func eachLookDrawsItsOwnColours() throws {
    // The page and the words on it change places, and a thing that stands on
    // the page is lighter than it in both.
    let (day, dark) = (
        try luminance(try drawn(Palette.bg, in: .aqua)),
        try luminance(try drawn(Palette.bg, in: .darkAqua))
    )
    #expect(day > 0.9 && dark < 0.02)
    for look in bothLooks {
        let page = try luminance(try drawn(Palette.bg, in: look))
        #expect(try luminance(try drawn(Palette.sheet, in: look)) > page)
        for choices in [Palette.fill, Palette.picked] {
            #expect(
                try luminance(try drawn(Palette.segment, in: look))
                    > luminance(try drawn(choices, in: look)))
        }
    }
    #expect(try luminance(try drawn(Palette.night, in: .darkAqua)) > dark)
}

@Test @MainActor func everyTextColourCanBeReadOnEveryGround() throws {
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
            try expectContrast(text, on: ground, atLeast: 4.5, "\(textName) on \(groundName)")
        }
    }
    // The dark ground of a shown secret or of a message that wasn't sent.
    for (textName, text) in [("ntext", Palette.ntext), ("ntext2", Palette.ntext2)] {
        for (groundName, ground) in [
            ("night", Palette.night), ("night2", Palette.night2), ("nrowTint", Palette.nrowTint),
        ] {
            try expectContrast(text, on: ground, atLeast: 4.5, "\(textName) on \(groundName)")
        }
    }
}

@Test @MainActor func codeColoursCanBeReadOnACodeBlock() throws {
    // A code block's ground is the side's colour, and night2 on the
    // dark ground. A comment is drawn in the quietest grey of each, already checked
    // above.
    let day = [
        Palette.codeKeyword, Palette.codeTitle, Palette.codeType, Palette.codeString,
        Palette.codeNumber, Palette.codeRemoved,
    ]
    for (number, colour) in day.enumerated() {
        try expectContrast(colour, on: Palette.side, atLeast: 4.5, "day colour \(number)")
    }
    let night = [
        Palette.ncodeKeyword, Palette.ncodeTitle, Palette.ncodeType, Palette.ncodeString,
        Palette.ncodeNumber, Palette.ncodeRemoved,
    ]
    for (number, colour) in night.enumerated() {
        try expectContrast(colour, on: Palette.night2, atLeast: 4.5, "night colour \(number)")
    }
}

@Test @MainActor func everyTilesMarkStandsOutFromItsGround() throws {
    // A mark that is not text needs 3 to 1.
    for tint in TileTint.allCases {
        let (ground, mark) = tint.colours
        try expectContrast(mark, on: ground, atLeast: 3, "\(tint)")
    }
}
