// The field a chat is renamed in, on a real view: a name half typed is saved
// when the owner goes to another page, and kept when the field only moves, or
// when only the chat's record goes, as it does while the service's chats are
// read again.

import AppKit
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

private let renamingTitle = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // ScreensTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens/Chat.renamingTitle.json")

private let chat = SessionId(rawValue: "ses_made_up_1")

/// Whether the chat's page is the one shown, and which of two places on it
/// holds the title.
@MainActor @Observable private final class PageShown {
    var isShown = true
    var titleIsBelow = false
}

/// The title's part of the chat's page.
private struct TitlePart: View {
    let context: ScreenContext
    let page: PageShown

    var body: some View {
        if page.isShown, let rename = context.rename(inTitleOf: chat) {
            if page.titleIsBelow {
                ChatRenameField(rename: rename, style: .body, context: context)
                    .padding(.top, 100)
            } else {
                ChatRenameField(rename: rename, style: .body, context: context)
            }
        }
    }
}

/// A window with the chat's title being renamed, half typed. The picture's
/// link is never opened, so an act ends as not sent.
@MainActor private final class RenamingWindow {
    let context: ScreenContext
    let page = PageShown()
    let rename: ChatRename
    private let window = NSWindow(
        contentRect: NSRect(x: -5000, y: -5000, width: 400, height: 200),
        styleMask: [.titled], backing: .buffered, defer: false)

    init() throws {
        let fixture = try JSONDecoder().decode(
            Fixture.self, from: Data(contentsOf: renamingTitle))
        context = ShellWindow.picture(of: fixture.pictureFrame()).context
        rename = try #require(context.rename(inTitleOf: chat))
        window.isReleasedWhenClosed = false
        window.contentView = NSHostingView(
            rootView: TitlePart(context: context, page: page).frame(width: 400, height: 200))
        window.orderFrontRegardless()
    }

    var showsTheField: Bool {
        window.contentView.map(holdsAField) ?? false
    }

    func close() {
        window.orderOut(nil)
    }
}

@MainActor private func holdsAField(_ view: NSView) -> Bool {
    view is NSTextField || view.subviews.contains(where: holdsAField)
}

/// Looks until it holds, for two seconds at most.
@MainActor private func holdsSoon(_ holds: () -> Bool) async throws -> Bool {
    for _ in 0..<40 where !holds() {
        try await Task.sleep(for: .milliseconds(50))
    }
    return holds()
}

@MainActor @Test(.timeLimit(.minutes(1))) func goingToAnotherPageSavesTheNameTyped() async throws {
    let window = try RenamingWindow()
    defer { window.close() }
    #expect(try await holdsSoon { window.showsTheField })
    window.rename.typed = "Taxes"
    window.page.isShown = false
    #expect(try await holdsSoon { window.rename.control.state == .ended(.notSent) })
    #expect(window.rename.typed == "Taxes")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameHalfTypedIsNotSavedWhenTheChatsAreReadAgain()
    async throws
{
    let window = try RenamingWindow()
    defer { window.close() }
    #expect(try await holdsSoon { window.showsTheField })
    window.rename.typed = "Tax inv"
    window.context.source.store.dropEverything()
    #expect(try await holdsSoon { !window.showsTheField })
    // As long as a save takes to start, and longer.
    try await Task.sleep(for: .milliseconds(200))
    #expect(window.rename.control.state == .ready)
    #expect(window.rename.typed == "Tax inv")
    #expect(!window.rename.isOver)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNameHalfTypedIsNotSavedWhenItsFieldOnlyMoves()
    async throws
{
    let window = try RenamingWindow()
    defer { window.close() }
    #expect(try await holdsSoon { window.rename.isDrawn })
    window.rename.typed = "Tax inv"
    window.page.titleIsBelow = true
    // As long as a save takes to start, and longer.
    try await Task.sleep(for: .milliseconds(300))
    #expect(window.showsTheField)
    #expect(window.rename.isDrawn)
    #expect(window.rename.control.state == .ready)
}
