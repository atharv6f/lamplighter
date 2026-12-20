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

/// Every label under this element, for a failure to say what VoiceOver hears.
@MainActor private func labels(under node: AnyObject) -> [String] {
    let children = (node.accessibilityChildren?() ?? nil) ?? []
    return children.flatMap { child -> [String] in
        let object = child as AnyObject
        let own = (object.accessibilityLabel?() ?? nil).map { [$0] } ?? []
        return own + labels(under: object)
    }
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
    window.orderFrontRegardless()
    host.layoutSubtreeIfNeeded()
    // SwiftUI builds what VoiceOver reads after it draws, on a later turn of
    // the main queue, so the test waits for the control to appear.
    var found = element(labelled: "Lamplighter. Running", under: host)
    var waits = 0
    while found == nil && waits < 100 {
        try await Task.sleep(for: .milliseconds(50))
        found = element(labelled: "Lamplighter. Running", under: host)
        waits += 1
    }
    let control = try #require(found, "VoiceOver hears: \(labels(under: host))")
    #expect(control.accessibilityPerformPress?() == true)
    // The press may reach the action on the main queue's next turn.
    var looks = 0
    while presses.count == 0 && looks < 40 {
        try await Task.sleep(for: .milliseconds(50))
        looks += 1
    }
    #expect(presses.count == 1)
    window.orderOut(nil)
}
