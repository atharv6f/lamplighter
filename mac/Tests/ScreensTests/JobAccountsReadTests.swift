// A job's form asks for the accounts itself. They were asked for from a view
// that draws nothing before the answer, so its task never ran, and the
// switches were missing until the Connections page had read the same list.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Screens

private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

/// The picture of a screen, as right after the app starts: nothing has read
/// the accounts yet. Its link is never opened, so a read of them fails.
@MainActor private func frameWithoutAccounts(_ screen: String) throws -> ShellFrame {
    let data = try Data(contentsOf: screens.appendingPathComponent("\(screen).json"))
    var fixture = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    let reads = try #require(fixture["reads"] as? [[String: Any]])
    let others = reads.filter { $0["method"] as? String != "connector.list" }
    try #require(others.count < reads.count)
    fixture["reads"] = others
    let left = try JSONSerialization.data(withJSONObject: fixture)
    return try JSONDecoder().decode(Fixture.self, from: left).pictureFrame()
}

@MainActor private func accountsAskedFor(in frame: ShellFrame) -> Bool {
    let state = frame.source.loader.state(Calls.connectorList, ConnectorListParams())
    if case .notAsked = state { return false }
    return true
}

@MainActor @Test(.timeLimit(.minutes(2)), arguments: ["JobForm", "JobEdit"])
func aJobsFormAsksForTheAccounts(screen: String) async throws {
    let frame = try frameWithoutAccounts(screen)
    #expect(!accountsAskedFor(in: frame))
    let host = NSHostingView(
        rootView: ShellWindow.picture(of: frame).frame(width: 1000, height: 700))
    // Far off every screen, and with no title bar: AppKit moves a window that
    // has one onto the screen, in front of whoever is working on this Mac.
    let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 1000, height: 700),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = host
    window.orderFrontRegardless()
    defer { window.orderOut(nil) }
    // A busy Mac, running every test at once, may take many seconds to draw.
    let end = ContinuousClock.now + .seconds(50)
    while !accountsAskedFor(in: frame) && ContinuousClock.now < end {
        host.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    #expect(accountsAskedFor(in: frame))
}
