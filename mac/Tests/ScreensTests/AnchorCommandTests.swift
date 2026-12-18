// The command the owner pastes into Terminal to change the key's anchor: a
// press on "Copy", made the way the accessibility system makes one, puts the
// command on the clipboard whole. The trial app never draws the key's page,
// which is the owner's own service's alone, so no UI test can click it.

import AppKit
import SwiftUI
import Testing

@testable import Screens

@MainActor @Test func aPressOnCopyPutsTheCommandOnTheClipboard() throws {
    let board = NSPasteboard.withUniqueName()
    defer { board.releaseGlobally() }
    let host = NSHostingView(rootView: AnchorCommand(command: "made-up command", board: board))
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 600, height: 200), styleMask: [.titled],
        backing: .buffered, defer: false)
    window.contentView = host
    window.orderFrontRegardless()
    defer { window.close() }
    host.layoutSubtreeIfNeeded()
    let copy = try #require(button(named: "Copy", under: host))
    #expect(copy.accessibilityPerformPress())
    #expect(board.string(forType: .string) == "made-up command")
}

/// The first button under the element whose label or title is the name,
/// as the accessibility system finds it.
@MainActor private func button(
    named name: String, under element: any NSAccessibilityProtocol
) -> (any NSAccessibilityProtocol)? {
    for case let child as any NSAccessibilityProtocol in element.accessibilityChildren() ?? [] {
        let named = child.accessibilityLabel() == name || child.accessibilityTitle() == name
        if child.accessibilityRole() == .button, named { return child }
        if let found = button(named: name, under: child) { return found }
    }
    return nil
}
