// The lamp in the Mac's menu bar. It is AppKit's status item, since the lamp
// needs a secondary click of its own. A click shows the panel under it; a
// secondary click, or a click with Control held, opens a short menu with
// "Open Lamplighter" and "Quit". Quit ends the app and leaves the service
// running. The lamp is always the owner's own service's, whatever the window
// shows, and it follows the main source as it changes.

import AppKit
import Core
import Design
import Observation
import SwiftUI
import Words

/// The app's item in the menu bar.
@MainActor public final class StatusItem: NSObject {
    private let item: NSStatusItem
    private let panel: PanelHost
    private let app: OwnersApp
    private let openWindow: @MainActor () -> Void

    /// Puts the lamp in the menu bar, with the main source's panel under it.
    /// `openWindow` brings the main window to the front, opening it if it is
    /// closed.
    public init(app: OwnersApp, openWindow: @escaping @MainActor () -> Void) {
        item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        panel = PanelHost { close in
            MenuBarPanel(app: app, openWindow: openWindow, close: close)
        }
        self.app = app
        self.openWindow = openWindow
        super.init()
        item.button?.target = self
        item.button?.action = #selector(clicked(_:))
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        drawWhenItChanges()
    }

    /// Takes the lamp out of the menu bar, for good.
    public func remove() {
        panel.close()
        NSStatusBar.system.removeStatusItem(item)
    }

    /// The menu bar's lamp: the main source's, never the trial copy's.
    private var lamp: Lamp {
        menuBarLamp(
            app.watcher.state, LampFacts(of: app.main), needsYou: app.needsYouToday)
    }

    /// Draws the lamp now, and again each time what it reads changes.
    private func drawWhenItChanges() {
        let now = withObservationTracking {
            lamp
        } onChange: { [weak self] in
            // The change is told before the value is written, so the lamp is
            // drawn again in a later turn of the main actor, once it is.
            Task { @MainActor in self?.drawWhenItChanges() }
        }
        draw(now)
    }

    private func draw(_ lamp: Lamp) {
        guard let button = item.button else { return }
        button.image = Self.image(of: lamp.light)
        let said = StatusWords.lampSays(lamp.line)
        button.setAccessibilityLabel(said.text)
        button.toolTip = said.text
    }

    /// The lamp's dot as the menu bar's picture. An unlit ring is a template,
    /// so it takes the menu bar's own ink, light or dark; the lit lamps keep
    /// their colours.
    private static func image(of light: LampLight) -> NSImage? {
        // Room around the dot for the lit lamp's halo.
        let renderer = ImageRenderer(
            content: Dot(light.dot, size: .size10).padding(Space.inControl)
                // The menu bar takes its look from the picture behind it, not
                // from the app. The light look's colours show on either.
                .environment(\.colorScheme, .light))
        renderer.scale = NSScreen.main?.backingScaleFactor ?? 2
        let image = renderer.nsImage
        image?.isTemplate = light == .ring
        return image
    }

    @objc private func clicked(_ sender: NSStatusBarButton) {
        let event = NSApp.currentEvent
        if event?.type == .rightMouseUp || event?.modifierFlags.contains(.control) == true {
            showMenu()
        } else {
            panel.toggle(under: sender)
        }
    }

    private func showMenu() {
        panel.close()
        let menu = NSMenu()
        let open = menu.addItem(
            withTitle: StatusWords.open.text, action: #selector(openClicked), keyEquivalent: "")
        open.target = self
        menu.addItem(.separator())
        menu.addItem(
            withTitle: StatusWords.quit.text, action: #selector(NSApplication.terminate(_:)),
            keyEquivalent: "q")
        // The menu is set for this click only, so a plain click still shows
        // the panel.
        item.menu = menu
        item.button?.performClick(nil)
        item.menu = nil
    }

    @objc private func openClicked() {
        openWindow()
    }
}

/// The status item's words.
private enum StatusWords {
    static let open: AppWords = "Open Lamplighter"
    static let quit: AppWords = "Quit"

    /// What VoiceOver says for the lamp, and its tooltip: the app's name and
    /// the lamp's line.
    static func lampSays(_ line: AppWords) -> AppWords {
        "Lamplighter: " + line
    }
}
