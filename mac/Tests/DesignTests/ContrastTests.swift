// The ask card's text is dark enough on its ground to read: each pair of
// colours it draws meets the 4.5 to 1 contrast that WCAG 2.2 asks of text
// under 18 points. The UI test's audit leaves contrast to this check, since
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
    let ground = Palette.bg
    #expect(try contrast(TextRole.askTitle.colour, on: ground) >= 4.5, "the title")
    #expect(try contrast(TextRole.askWhy.colour, on: ground) >= 4.5, "the lines after it")
    for kind in [ButtonKind.ink, .line, .remove] {
        let colours = CanvasButtonStyle(kind).kindColours
        #expect(try contrast(colours.words, on: colours.ground) >= 4.5, "the \(kind) control")
    }
}
