// The name and the lamp at the top of the side menu open the status page for
// VoiceOver and Voice Control too, which press a control through the Mac's
// accessibility interface rather than with the pointer.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// Counts the presses of a control.
@MainActor private final class Presses {
    var count = 0
}

/// The first element under this one that VoiceOver reads with the label.
@MainActor private func element(labelled label: String, under node: AnyObject) -> AnyObject? {
    let children = (node.accessibilityChildren?() ?? nil) ?? []
    for child in children {
        let object = child as AnyObject
        if (object.accessibilityLabel?() ?? nil) == label { return object }
        if let found = element(labelled: label, under: object) { return found }
    }
    return nil
}

@MainActor @Test(.timeLimit(.minutes(1))) func theBrandOpensItsPageWhenPressedForVoiceOver()
    async throws
{
    let presses = Presses()
    let brand = SideBrand(
        "Lamplighter", line: "Running", lamp: .lamp, tone: .quiet, isHere: false
    ) { presses.count += 1 }
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 260, height: 80), styleMask: [.titled],
        backing: .buffered, defer: false)
    let host = NSHostingView(rootView: brand.frame(width: 260))
    window.contentView = host
    window.layoutIfNeeded()
    let control = try #require(element(labelled: "Lamplighter. Running", under: host))
    #expect(control.accessibilityPerformPress?() == true)
    // The press may reach the action on the main queue's next turn.
    var looks = 0
    while presses.count == 0 && looks < 40 {
        try await Task.sleep(for: .milliseconds(50))
        looks += 1
    }
    #expect(presses.count == 1)
}
