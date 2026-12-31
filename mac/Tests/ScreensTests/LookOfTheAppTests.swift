// The look the owner picks reaches every window of the app, whatever the
// Mac's own look, and with none picked a window takes the Mac's.

import AppKit
import SwiftUI
import Testing

@testable import Design
@testable import Screens

@MainActor private func newWindow() -> NSWindow {
    NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 400, height: 300), styleMask: [.titled],
        backing: .buffered, defer: true)
}

@MainActor private func drawnLook(of window: NSWindow) -> NSAppearance.Name? {
    window.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua])
}

@MainActor @Test func aWindowTakesTheLookPicked() async throws {
    let app = NSApplication.shared
    let before = app.appearance
    defer { app.appearance = before }
    let window = newWindow()
    window.isReleasedWhenClosed = false
    defer { window.close() }
    // AppKit tells the windows that are open of a new look, a little after.
    window.orderFrontRegardless()
    app.draw(dark: true)
    #expect(try await comesTrue { drawnLook(of: window) == .darkAqua })
    #expect(drawnLook(of: newWindow()) == .darkAqua)
    app.draw(dark: false)
    #expect(try await comesTrue { drawnLook(of: window) == .aqua })
    // The Mac's own look, whichever it has while this runs.
    app.draw(dark: nil)
    #expect(app.appearance == nil)
}

@MainActor @Test func aDiagramsPageTakesTheGroundOfItsBlock() {
    let day = Palette.pageGround(on: .day, in: .light)
    #expect(day.css == "#F5F4F1" && !day.isDark)
    let dark = Palette.pageGround(on: .day, in: .dark)
    #expect(dark.css == "#1C1B19" && dark.isDark)
    let night = Palette.pageGround(on: .night, in: .light)
    #expect(night.css == "#272420" && night.isDark)
}
