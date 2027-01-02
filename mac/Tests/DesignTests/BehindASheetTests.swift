// Behind an open sheet a button can't be pressed, and is drawn as it was
// before the sheet opened, whether it could be pressed then or not.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// Two buttons of each look that turns pale: one that can be pressed and one
/// that can't.
private struct MadeUpPage: View {
    let isCovered: Bool

    var body: some View {
        VStack {
            buttons
            buttons.disabled(true)
        }
        .frame(width: 240, height: 320)
        .liesBehindASheet(isCovered)
    }

    private var buttons: some View {
        VStack {
            Button("Save") {}.buttonStyle(.canvas(.ink))
            Button("Change") {}.buttonStyle(.settingWord)
            Button("Go on") {}.buttonStyle(.street(.main))
            Button("Read more") {}.buttonStyle(.press(.link))
            SendButton(.send, "Send", tip: "Made up") {}
        }
    }
}

@MainActor private func picture(of view: NSView) throws -> Data {
    for _ in 0..<5 {
        view.layoutSubtreeIfNeeded()
        RunLoop.main.run(until: Date().addingTimeInterval(0.01))
    }
    let drawn = try #require(view.bitmapImageRepForCachingDisplay(in: view.bounds))
    view.cacheDisplay(in: view.bounds, to: drawn)
    return try #require(drawn.tiffRepresentation)
}

@MainActor @Test func buttonsBehindASheetLookAsTheyDid() throws {
    let host = NSHostingView(rootView: MadeUpPage(isCovered: false))
    host.frame = CGRect(x: 0, y: 0, width: 240, height: 320)
    let before = try picture(of: host)
    host.rootView = MadeUpPage(isCovered: true)
    #expect(try picture(of: host) == before)
    // The two kinds differ, or this check would prove nothing.
    let allOff = NSHostingView(rootView: MadeUpPage(isCovered: false).disabled(true))
    allOff.frame = host.frame
    #expect(try picture(of: allOff) != before)
}
