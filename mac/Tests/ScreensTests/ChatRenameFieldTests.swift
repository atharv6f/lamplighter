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

/// The picture of a chat whose title is being renamed. Its link is never
/// opened, so an act ends as not sent.
@MainActor private func renamingFrame() throws -> ShellFrame {
    try JSONDecoder().decode(Fixture.self, from: Data(contentsOf: renamingTitle)).pictureFrame()
}

/// Which of two places on its page holds the title.
@MainActor @Observable private final class TitlePlace {
    var isBelow = false
}

/// The title's part of the chat's page.
private struct TitlePart: View {
    let context: ScreenContext
    let place: TitlePlace

    var body: some View {
        if let rename = context.rename(inTitleOf: chat) {
            if place.isBelow {
                ChatRenameField(rename: rename, style: .body, context: context)
                    .padding(.top, 100)
            } else {
                ChatRenameField(rename: rename, style: .body, context: context)
            }
        }
    }
}

/// The rename whose field `shell` draws in the chat's title, with a name
/// half typed. Its field leaves the keyboard alone: where the keyboard goes
/// as a window opens differs between Macs, and a field that lost it before a
/// name was typed would close.
@MainActor private func renameHalfTyped(in shell: ShellWindow) throws -> ChatRename {
    let rename = try #require(shell.context.rename(inTitleOf: chat))
    rename.tookTheKeyboard()
    rename.typed = "Taxes"
    return rename
}

/// What a wait saw when it gave up.
private struct NeverHeld: Error, CustomStringConvertible {
    let description: String
}

/// A view in a window far off every screen.
@MainActor private final class ShownWindow {
    private let window: NSWindow
    private let host: NSView

    init(_ view: some View) {
        host = NSHostingView(rootView: view.frame(width: 1000, height: 700))
        window = NSWindow(
            contentRect: NSRect(x: -5000, y: -5000, width: 1000, height: 700),
            styleMask: [.titled], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = host
        window.orderFrontRegardless()
    }

    /// The fields drawn now.
    var fields: [NSTextField] {
        func fields(in view: NSView) -> [NSTextField] {
            ((view as? NSTextField).map { [$0] } ?? []) + view.subviews.flatMap(fields)
        }
        return fields(in: host)
    }

    /// Lets the view draw until it holds. A busy Mac, running every test at
    /// once, may take many seconds to draw. A wait that gives up says what it
    /// saw, since a test's time limit would say nothing.
    func draws(_ rename: ChatRename, until holds: () -> Bool) async throws {
        let end = ContinuousClock.now + .seconds(50)
        while !holds() {
            guard ContinuousClock.now < end else { throw NeverHeld(description: seen(rename)) }
            host.layoutSubtreeIfNeeded()
            try await Task.sleep(for: .milliseconds(20))
        }
    }

    func lays() { host.layoutSubtreeIfNeeded() }

    func seen(_ rename: ChatRename) -> String {
        let keyboard = window.firstResponder.map { String(describing: type(of: $0)) }
        return "typed \(rename.typed), \(rename.control.state), over \(rename.isOver), "
            + "\(fields.count) fields, keyboard in \(keyboard ?? "nothing")"
    }

    func close() {
        window.orderOut(nil)
    }
}

@MainActor @Test(.timeLimit(.minutes(2))) func goingToAnotherPageSavesTheNameTyped() async throws {
    let frame = try renamingFrame()
    let shell = ShellWindow.picture(of: frame)
    let rename = try renameHalfTyped(in: shell)
    let window = ShownWindow(shell)
    defer { window.close() }
    try await window.draws(rename, until: { !window.fields.isEmpty })
    #expect(rename.control.state == .ready)
    frame.navigation.openTop(.home)
    try await window.draws(rename, until: { rename.control.state == .ended(.notSent) })
    #expect(rename.typed == "Taxes")
}

@MainActor @Test(.timeLimit(.minutes(2))) func theSettingsSaveTheNameTypedInARow() async throws {
    let frame = try renamingFrame()
    let shell = ShellWindow.picture(of: frame)
    let rename = try renameHalfTyped(in: shell)
    shell.context.beginRenaming(chat, in: .row)
    rename.tookTheKeyboard()
    let window = ShownWindow(shell)
    defer { window.close() }
    try await window.draws(rename, until: { !window.fields.isEmpty })
    #expect(rename.control.state == .ready)
    // Their side menu takes the place of the one with the chats.
    frame.navigation.openTop(.settings(.general))
    try await window.draws(rename, until: { rename.control.state == .ended(.notSent) })
    #expect(rename.typed == "Taxes")
}

@MainActor @Test(.timeLimit(.minutes(2))) func aFieldThatGoesByItselfSavesNothing() async throws {
    let context = ShellWindow.picture(of: try renamingFrame()).context
    let place = TitlePlace()
    let rename = try #require(context.rename(inTitleOf: chat))
    let window = ShownWindow(TitlePart(context: context, place: place))
    defer { window.close() }
    try await window.draws(rename, until: { !window.fields.isEmpty })
    rename.typed = "Tax inv"

    // To another place on the page, as a row goes to another folder.
    let first = try #require(window.fields.first)
    place.isBelow = true
    try await window.draws(rename, until: { window.fields.contains { $0 !== first } })
    #expect(rename.control.state == .ready)

    // With its record, while the service's chats are read again.
    context.source.store.dropEverything()
    try await window.draws(rename, until: { window.fields.isEmpty })
    // As long as a save takes to start, and longer.
    try await Task.sleep(for: .milliseconds(200))
    #expect(rename.control.state == .ready)
    #expect(rename.typed == "Tax inv")
    #expect(!rename.isOver)
}

/// Prints what the field does as the window opens with the keyboard asked
/// for, to find why the wait never ended on GitHub's Mac. Not for main.
@MainActor @Test(.timeLimit(.minutes(2))) func whatTheKeyboardDoesAsTheWindowOpens() async throws {
    let frame = try renamingFrame()
    let shell = ShellWindow.picture(of: frame)
    let rename = try #require(shell.context.rename(inTitleOf: chat))
    let window = ShownWindow(shell)
    defer { window.close() }
    let start = ContinuousClock.now
    var last = ""
    func look(until holds: () -> Bool) async throws {
        let end = ContinuousClock.now + .seconds(20)
        while !holds(), ContinuousClock.now < end {
            window.lays()
            let now = window.seen(rename) + ", asks \(rename.takesTheKeyboard)"
            if now != last { print("RENAME WINDOW \(ContinuousClock.now - start): \(now)") }
            last = now
            try await Task.sleep(for: .milliseconds(20))
        }
        print("RENAME WINDOW \(ContinuousClock.now - start): held \(holds())")
    }
    try await look(until: { !window.fields.isEmpty })
    rename.typed = "Taxes"
    frame.navigation.openTop(.home)
    try await look(until: { rename.control.state == .ended(.notSent) })
}
