// The app draws in the light appearance whatever the Mac's: the owner's app
// takes it before its window first opens, and a window then takes it with
// the Mac in its dark mode. While the Mac asks for more contrast, it is the
// light appearance's higher-contrast form.

import AppKit
import Testing

@testable import Screens

/// Runs the body with the Mac's look set to dark for the application, then
/// puts back the look it had.
@MainActor private func withTheMacInDarkMode(_ body: () -> Void) {
    let app = NSApplication.shared
    let before = app.appearance
    defer { app.appearance = before }
    app.appearance = NSAppearance(named: .darkAqua)
    body()
}

@MainActor private func drawnLook(of window: NSWindow) -> NSAppearance.Name? {
    window.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua])
}

@MainActor @Test func theOwnersAppTakesTheLightAppearanceBeforeItsWindowOpens() {
    withTheMacInDarkMode {
        DockAndMenuBar().applicationWillFinishLaunching(
            Notification(name: NSApplication.willFinishLaunchingNotification))
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
            backing: .buffered, defer: true)
        #expect(drawnLook(of: window) == .aqua)
    }
}

@MainActor @Test func aWindowDrawsDarkWhenTheAppTakesNoAppearance() {
    // The check above would pass on a Mac in light mode whatever the app
    // did, so this one shows the dark look reaches a window when nothing
    // stops it.
    withTheMacInDarkMode {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
            backing: .buffered, defer: true)
        #expect(drawnLook(of: window) == .darkAqua)
    }
}

@Test func theLightAppearanceIsOfHigherContrastWhenTheMacAsks() {
    #expect(lightAppearance(increasedContrast: true) == .accessibilityHighContrastAqua)
    #expect(lightAppearance(increasedContrast: false) == .aqua)
}

@MainActor @Test func theAppKeepsTheHigherContrastItWasToldWhenItStarts() {
    let app = NSApplication.shared
    let before = app.appearance
    defer {
        app.contrastChanged(increased: false)
        app.appearance = before
    }
    app.contrastChanged(increased: true)
    // The Dock's delegate takes the light appearance again as the app starts.
    DockAndMenuBar().applicationWillFinishLaunching(
        Notification(name: NSApplication.willFinishLaunchingNotification))
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.titled],
        backing: .buffered, defer: true)
    #expect(
        window.effectiveAppearance.bestMatch(from: [.aqua, .accessibilityHighContrastAqua])
            == .accessibilityHighContrastAqua)
}
