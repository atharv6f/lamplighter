// An artifact beside its chat, in the app's whole window: its page is drawn
// from what the read gave, with the room the design gives it, and what was
// typed into it is still there when the window comes back.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Screens

private let chatFixture = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Chat.json")

/// The answer of the read of an artifact with one part.
private func answer() -> Json {
    let parts = #"""
        [{"id": "p-000000000001", "kind": "page", "parent": null, "name": "", "settings": {},
          "body": {"html": "<h1 id=t>Rent or buy</h1><input id=price>"}}]
        """#
    return .object([
        "artifact": .object([
            "id": .string("a-00000000000a"), "type": .string("page"),
            "title": .string("Rent or buy"), "private": .bool(false), "outside": .bool(false),
            "version": .int(1),
        ]),
        "version": .int(1),
        "look": .object([
            "name": .string("Plain"), "page_color": .string("#ffffff"),
            "text_color": .string("#111111"), "quiet_color": .string("#777777"),
            "accent_color": .string("#3355cc"), "heading_font": .string("Avenir Next"),
            "text_font": .string("Georgia"), "heading_size": .int(22), "text_size": .int(12),
            "spacing": .string("normal"), "corners": .int(6),
        ]),
        "parts": .string(parts), "next_offset": .null, "rev": .string("1"),
        "at_pos": .int(1),
    ])
}

/// The app's window at an artifact beside the made-up chat of the pictures.
@MainActor private func windowShown() throws -> NSWindow {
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
    let fixture = try JSONDecoder().decode(
        Fixture.self, from: JSONEncoder().encode(Json.object(fields)))
    let frame = fixture.pictureFrame()
    frame.source.loader.holdAnswers([
        HeldAnswer(method: "artifact.get", params: [:], answer: .result(answer()))
    ])
    return window(of: frame)
}

/// A window off every screen that shows the frame.
@MainActor private func window(of frame: ShellFrame) -> NSWindow {
    let window = NSWindow(
        contentRect: NSRect(x: -9000, y: -9000, width: 1440, height: 900),
        styleMask: [.borderless], backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(
        rootView: ShellWindow.picture(of: frame).frame(width: 1440, height: 900))
    window.orderFrontRegardless()
    return window
}

@MainActor private func page(in view: NSView?) -> WalledWebView? {
    guard let view else { return nil }
    if let page = view as? WalledWebView { return page }
    return view.subviews.lazy.compactMap { page(in: $0) }.first
}

@MainActor private func ask(_ page: WalledWebView?, _ script: String) async -> String? {
    try? await page?.callAsyncJavaScript(script, arguments: [:], contentWorld: .page) as? String
}

/// Looks again until it is so, for up to 20 seconds: a busy Mac takes long to
/// draw a page.
@MainActor private func comesTrue(
    in window: NSWindow, _ isSo: @MainActor () async -> Bool
) async throws -> Bool {
    for _ in 0..<200 {
        window.contentView?.layoutSubtreeIfNeeded()
        if await isSo() { return true }
        try await Task.sleep(for: .milliseconds(100))
    }
    return false
}

@Suite(.serialized) @MainActor struct ArtifactPanelTests {
    @Test(.timeLimit(.minutes(2)))
    func aPageOpensBesideItsChatAndKeepsWhatWasTyped() async throws {
        let window = try windowShown()
        defer { window.close() }
        #expect(
            try await comesTrue(in: window) {
                await ask(page(in: window.contentView), "return t.textContent") == "Rent or buy"
            })
        let shown = try #require(page(in: window.contentView))
        // The window without its side menu and the chat beside the page.
        #expect(shown.frame.width > 600)
        #expect(shown.frame.height > 700)
        _ = await ask(shown, "price.value = '420'")

        let content = window.contentView
        window.contentView = NSView()
        try await Task.sleep(for: .milliseconds(500))
        window.contentView = content
        try await Task.sleep(for: .milliseconds(500))
        #expect(try await comesTrue(in: window) { page(in: content)?.window != nil })
        #expect(await ask(page(in: content), "return price.value") == "420")
    }

    @Test(.timeLimit(.minutes(2)))
    func whatACommentChangedIsMarkedInThePage() async throws {
        let commented = chatFixture.deletingLastPathComponent()
            .appendingPathComponent("Chat.commented.json")
        let window = window(of: try Fixture(contentsOf: commented).pictureFrame())
        defer { window.close() }
        #expect(
            try await comesTrue(in: window) {
                await ask(
                    page(in: window.contentView),
                    "return document.querySelector('[data-lamplighter]')?.textContent ?? ''"
                )?.hasPrefix("What to ask") == true
            })
    }

    @Test(.timeLimit(.minutes(2)))
    func anEarlierVersionStandsInThePlaceOfTheNewest() async throws {
        let earlier = chatFixture.deletingLastPathComponent()
            .appendingPathComponent("Chat.earlierArtifact.json")
        let window = window(of: try Fixture(contentsOf: earlier).pictureFrame())
        defer { window.close() }
        let questions = "return document.querySelector('li')?.textContent"
        #expect(
            try await comesTrue(in: window) {
                await ask(page(in: window.contentView), questions) == "When the lift is repaired"
            })
    }

    @Test(.timeLimit(.minutes(1))) func theSameTextIsNotLoadedAnew() async throws {
        let page = WalledPage()
        await page.open("<p>Rent or buy")
        let first = try #require(page.view)
        await page.open("<p>Rent or buy")
        #expect(page.view === first)
        await page.open("<p>Buy")
        #expect(page.view !== first)
        #expect(page.view != nil)
    }
}
