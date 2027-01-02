// Pictures of a page a model wrote, beside its chat with the menu of its links
// open, with the question of what its button proposes, and of the card under one
// of its numbers. Every word is made up.

import AppKit
import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing
import WebKit

@testable import Screens

private let pages = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // GalleryTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()  // Gallery
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/pages")
private let fixture = pages.appendingPathComponent("Chat.page.json")

// The limit is there for a page that never ends. All pictures start at once and
// take turns on the main thread, so it also counts the wait behind the others:
// about 105 seconds on GitHub's Macs, and more than two minutes on a slow one.
@Test(
    .timeLimit(.minutes(10)),
    arguments: [("Chat.page.json", "Page"), ("Chat.pageAsks.json", "PageAsks")])
@MainActor func aPageBesideItsChat(_ file: String, _ name: String) async throws {
    let fixture = try Fixture(contentsOf: pages.appendingPathComponent(file))
    let size = CGSize(width: fixture.app.width, height: fixture.app.height)
    let window = NSWindow(
        contentRect: CGRect(origin: CGPoint(x: -9000, y: -9000), size: size),
        styleMask: .borderless, backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.appearance = NSAppearance(named: .aqua)
    let host = NSHostingView(
        rootView: ShellWindow.picture(of: fixture.pictureFrame())
            .frame(width: size.width, height: size.height))
    window.contentView = host
    window.orderFrontRegardless()
    defer { window.close() }
    let page = try #require(await drawnPage(in: host))
    // A web view draws nothing in a picture. WebKit gives the page as a PDF,
    // whose letters come out the same on every Mac, also on a sharper screen.
    let settings = WKPDFConfiguration()
    settings.rect = page.bounds
    let drawn = NSImageView(frame: page.bounds)
    drawn.image = NSImage(data: try await page.pdf(configuration: settings))
    drawn.imageScaling = .scaleAxesIndependently
    page.addSubview(drawn)
    host.layoutSubtreeIfNeeded()
    expectPicture(from: host, named: name, in: "screens")
}

/// The page's view, once the page has drawn its rows.
@MainActor private func drawnPage(in host: NSView) async throws -> WKWebView? {
    for _ in 0..<200 {
        host.layoutSubtreeIfNeeded()
        if let page = webView(in: host),
            try await page.evaluateJavaScript("document.querySelectorAll('tr').length") as? Int == 4
        {
            return page
        }
        try await Task.sleep(for: .milliseconds(100))
    }
    return nil
}

@MainActor private func webView(in view: NSView) -> WKWebView? {
    (view as? WKWebView) ?? view.subviews.lazy.compactMap { webView(in: $0) }.first
}

@Test @MainActor func theCardUnderANumber() async throws {
    let frame = try Fixture(contentsOf: fixture).pictureFrame()
    let loader = frame.source.loader
    loader.holdAnswers([
        HeldAnswer(
            method: "page.behind", params: [:],
            answer: .result(
                .object([
                    "sheet": .string("a-00000000000b"), "title": .string("Training"),
                    "columns": .array(["Day", "Exercise", "Weight"].map(Json.string)),
                    "rows": .array([
                        row("p-1", "December 1", "Squat", "80"),
                        row("p-3", "December 5", "Squat", "85"),
                    ]),
                    "count": .int(61), "at_pos": .int(1),
                ])))
    ])
    let numbers = PageNumbers(ArtifactId(rawValue: "a-00000000000a"), loader: loader)
    await numbers.hear(
        #"{"behind": "{\"table\":\"Training\",\"rows\":[\"p-1\"]}","#
            + #" "words": "85 kg best squat", "left": 60, "bottom": 40}"#)
    let view = NumberCardView(
        numbers: numbers, session: SessionId(rawValue: "ses_made_up_1"),
        context: ShellWindow.picture(of: frame).context
    )
    .frame(height: 280)
    expectPicture(of: whitePage { view }, width: 480, named: "Number card", in: "blocks")
}

private func row(_ id: String, _ cells: String...) -> Json {
    .object(["part": .string(id), "cells": .array(cells.map(Json.string))])
}
