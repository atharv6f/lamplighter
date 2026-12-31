// The app's whole window with an artifact beside a chat, for the tests that
// press and type in its page.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit

@testable import Screens

private let chatFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Chat.json")

/// The app's window at an artifact beside the made-up chat of the pictures.
/// `local` is what only the views hold, as a picture's fixture gives it.
@MainActor func artifactWindow(
    _ answers: [HeldAnswer], local: [String: Json] = [:]
) throws -> NSWindow {
    window(of: ShellWindow.picture(of: try artifactFrame(answers, local: local)))
}

/// What that window is drawn from.
@MainActor func artifactFrame(
    _ answers: [HeldAnswer], local: [String: Json] = [:]
) throws -> ShellFrame {
    let data = try Data(contentsOf: chatFixture)
    guard case .object(var fields) = try JSONDecoder().decode(Json.self, from: data),
        case .object(let route)? = fields["route"], case .object(var shown)? = route["chat"],
        case .object(var hello)? = fields["hello"],
        case .array(let offered)? = hello["capabilities"]
    else { throw CocoaError(.fileReadCorruptFile) }
    shown["artifact"] = .string("a-00000000000a")
    fields["route"] = .object(["artifact": .object(shown)])
    hello["capabilities"] = .array(offered + [.string("artifacts")])
    fields["hello"] = .object(hello)
    fields["local"] = .object(local)
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    let frame = fixture.pictureFrame()
    frame.source.loader.holdAnswers(answers)
    return frame
}

/// A window off every screen that shows the view.
@MainActor func window(of view: some View) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: view.frame(width: 1440, height: 900))
    window.orderFrontRegardless()
    return window
}

/// The artifact's page in a window.
@MainActor func artifactPage(in view: NSView?) -> WalledWebView? {
    guard let view else { return nil }
    if let page = view as? WalledWebView { return page }
    return view.subviews.lazy.compactMap { artifactPage(in: $0) }.first
}

/// What a script gives in the page.
@MainActor func asked(_ page: WalledWebView?, _ script: String) async -> String? {
    try? await page?.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}
