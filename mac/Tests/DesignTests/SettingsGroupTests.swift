// A menu that a settings row opens hangs down over the note under the card,
// and stands over it: the note's words neither show through it nor take a
// press meant for it.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// The group with one row and a note under the card, and, when `menu` is
/// set, a red block in place of an open menu: it hangs from the row far past
/// the note, as the open list of modes does, and is wider than the card.
@MainActor private func group(menu: Bool) -> some View {
    SettingsGroup(note: "Made-up words under the card, long enough to cross it") {
        Color.clear.frame(height: 30)
            .overlay(alignment: .top) {
                if menu {
                    Rectangle().fill(.red).frame(width: 400, height: 400)
                        .frame(height: 30, alignment: .top)
                }
            }
    }
    .frame(width: 320)
}

/// How many points of the picture are drawn dark, as only the note's letters
/// are: the card is light, and the block is red. A letter drawn over the
/// block shows as dark too, alone or blended with the red.
@MainActor private func letterPoints(_ view: some View) throws -> Int {
    let renderer = ImageRenderer(content: view)
    renderer.scale = 1
    let pixels = NSBitmapImageRep(cgImage: try #require(renderer.cgImage))
    var letters = 0
    for y in 0..<pixels.pixelsHigh {
        for x in 0..<pixels.pixelsWide {
            guard let colour = pixels.colorAt(x: x, y: y)?.usingColorSpace(.sRGB),
                colour.alphaComponent > 0.5
            else { continue }
            if colour.redComponent < 0.6 && colour.greenComponent < 0.6
                && colour.blueComponent < 0.6
            {
                letters += 1
            }
        }
    }
    return letters
}

@MainActor @Test func aMenuOpenedFromACardStandsOverTheNoteUnderIt() throws {
    // With no menu open the note's letters are there to find.
    #expect(try letterPoints(group(menu: false)) > 0)
    #expect(try letterPoints(group(menu: true)) == 0)
}
