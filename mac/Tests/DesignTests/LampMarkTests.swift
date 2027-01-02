// The lamp: what it says is told by how much of it is filled, so it reads in
// the menu bar too, where it has one colour.

import AppKit
import SwiftUI
import Testing

@testable import Design

@MainActor @Test func theMenuBarsLampFillsWithWhatItSays() throws {
    let running = try ink(in: .running)
    let paused = try ink(in: .paused)
    let notRunning = try ink(in: .notRunning)
    #expect(running > paused)
    #expect(paused > notRunning)
    #expect(notRunning > 0)
    // The dot is a view of its own over the picture.
    #expect(try ink(in: .needsYou) == running)
}

@MainActor @Test func theMenuBarsLampTakesTheBarsOwnInk() throws {
    for look in LampLook.allCases {
        let picture = try #require(MenuBarLamp.picture(of: look, scale: 2))
        #expect(picture.isTemplate)
        #expect(picture.size == NSSize(width: 18, height: 18))
    }
}

@MainActor @Test func onlyALampThatIsOutHasNoLight() throws {
    for look in LampLook.allCases {
        let drawn = try pixels(of: LampMark(look, size: .greeting))
        #expect(drawn.contains(where: isAmber) == (look != .notRunning), "\(look)")
    }
}

@Test func theDotStaysInsideTheLampsSquare() {
    let dot = LampDot.place(in: MenuBarLamp.side)
    #expect(CGRect(x: 0, y: 0, width: 18, height: 18).contains(dot))
}

/// How many pixels of the menu bar's lamp are filled.
@MainActor private func ink(in look: LampLook) throws -> Int {
    let picture = try #require(MenuBarLamp.picture(of: look, scale: 2))
    let data = try #require(picture.tiffRepresentation)
    let drawn = try #require(NSBitmapImageRep(data: data))
    return (0..<drawn.pixelsHigh).reduce(0) { filled, y in
        filled
            + (0..<drawn.pixelsWide).count { x in
                (drawn.colorAt(x: x, y: y)?.alphaComponent ?? 0) > 0.5
            }
    }
}
