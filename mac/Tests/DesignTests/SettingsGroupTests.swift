// A menu that a settings row opens hangs down over the note under the card,
// and stands over it: the note's words neither show through it nor take a
// press meant for it.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor @Test func aMenuOpenedFromACardStandsOverTheNoteUnderIt() throws {
    // In place of the menu, a red block that hangs from the row far past the
    // note, as the open list of modes does, and is wider than the card.
    let group = SettingsGroup(note: "Made-up words under the card, long enough to cross it") {
        Color.clear.frame(height: 30)
            .overlay(alignment: .top) {
                Rectangle().fill(.red).frame(width: 400, height: 400)
                    .frame(height: 30, alignment: .top)
            }
    }
    .frame(width: 320)
    let renderer = ImageRenderer(content: group)
    renderer.scale = 1
    let image = try #require(renderer.cgImage)
    let pixels = NSBitmapImageRep(cgImage: image)
    // The note is the group's last line: every point of its bottom rows is
    // the block's red, with no letter of the note drawn on it.
    var lettersShown = 0
    for y in (pixels.pixelsHigh - 14)..<pixels.pixelsHigh {
        for x in 0..<pixels.pixelsWide {
            guard let colour = pixels.colorAt(x: x, y: y)?.usingColorSpace(.sRGB) else { continue }
            if colour.redComponent < 0.9 || colour.greenComponent > 0.2 { lettersShown += 1 }
        }
    }
    #expect(lettersShown == 0)
}
