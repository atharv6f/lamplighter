// A page asks for what it draws from by itself. A view that draws nothing
// before the answer has no task to ask with: a job's form had no account
// switches until the Connections page had read the same list.

import AppKit
import Foundation
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

private let screens = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

/// The picture of a screen, as right after the app starts: nothing has asked
/// for this read yet. Its link is never opened, so asking for it fails.
@MainActor private func frame(of screen: String, without method: String) throws -> ShellFrame {
    let data = try Data(contentsOf: screens.appendingPathComponent("\(screen).json"))
    var fixture = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    let reads = try #require(fixture["reads"] as? [[String: Any]])
    if method == "session.timeline" {
        // A chat is drawn from the store, so its answer is a table there.
        var records = try #require(fixture["records"] as? [String: Any])
        try #require(records.removeValue(forKey: "timelines") != nil)
        fixture["records"] = records
    } else {
        let others = reads.filter { $0["method"] as? String != method }
        try #require(others.count < reads.count)
        fixture["reads"] = others
    }
    let left = try JSONSerialization.data(withJSONObject: fixture)
    return try JSONDecoder().decode(Fixture.self, from: left).pictureFrame()
}

@MainActor private func isHeld(_ method: String, in frame: ShellFrame) -> Bool {
    frame.source.loader.entries.contains { $0.key.call == method && $0.value.screens > 0 }
}

@MainActor
@Test(
    .timeLimit(.minutes(2)),
    arguments: [
        ("JobForm", "connector.list"), ("JobEdit", "connector.list"),
        ("Job", "job.list"), ("JobEdit", "job.list"),
        ("JobForm", "skill.list"), ("JobEdit", "skill.list"),
        ("Skill", "job.list"), ("Connector", "job.list"), ("ConnectorReview", "job.list"),
        ("Skills.deleting", "job.list"),
        ("ModelDown", "job.list"), ("ChatReview", "copy.list"),
        ("ChatCodeDetails", "copy.changes"),
        ("Jobs", "job.runs"), ("Jobs.week", "job.runs"), ("Job", "session.timeline"),
        ("Activity", "activity.board"), ("Activity.nothing", "activity.board"),
        ("ActivityOne.run", "run.get"), ("ActivityOne.run", "job.list"),
        ("ActivityOne.run", "session.timeline"),
    ])
func aPageAsksForWhatItDrawsFrom(screen: String, method: String) async throws {
    let frame = try frame(of: screen, without: method)
    #expect(!isHeld(method, in: frame))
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
    while !isHeld(method, in: frame) && ContinuousClock.now < end {
        host.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    #expect(isHeld(method, in: frame))
}
