// The look the owner picks reaches every window of the app, whatever the
// Mac's own look, and with none picked a window takes the Mac's.

import AppKit
import SwiftUI
import Testing

@testable import Design
@testable import Screens

/// Runs the body, then puts back the look the application had.
@MainActor private func keepingTheLook(_ body: () -> Void) {
    let app = NSApplication.shared
    let before = app.appearance
    defer { app.appearance = before }
    body()
}

@MainActor private func newWindow() -> NSWindow {
    NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
        backing: .buffered, defer: true)
}

@MainActor private func drawnLook(of window: NSWindow) -> NSAppearance.Name? {
    window.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua])
}

@MainActor @Test func aWindowTakesTheLookPicked() {
    keepingTheLook {
        let app = NSApplication.shared
        let window = newWindow()
        app.draw(dark: true)
        #expect(drawnLook(of: window) == .darkAqua)
        #expect(drawnLook(of: newWindow()) == .darkAqua)
        app.draw(dark: false)
        #expect(drawnLook(of: window) == .aqua)
        // The Mac's own look, whichever it has while this runs.
        app.draw(dark: nil)
        #expect(app.appearance == nil)
    }
}

@MainActor @Test func aDiagramsPageTakesTheGroundOfItsBlock() {
    let day = Palette.pageGround(on: .day, in: .light)
    #expect(day.css == "#F5F4F1" && !day.isDark)
    let dark = Palette.pageGround(on: .day, in: .dark)
    #expect(dark.css == "#1C1B19" && dark.isDark)
    let night = Palette.pageGround(on: .night, in: .light)
    #expect(night.css == "#272420" && night.isDark)
}
