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
@testable import Design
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

/// Whether its page shows the title, and in which of two places.
@MainActor @Observable private final class TitlePlace {
    var isShown = true
    var isBelow = false
}

/// The title's part of the chat's page.
private struct TitlePart: View {
    let context: ScreenContext
    let place: TitlePlace

    var body: some View {
        if place.isShown, let rename = context.rename(inTitleOf: chat) {
            if place.isBelow {
                ChatRenameField(rename: rename, style: .body, context: context)
                    .padding(.top, 100)
            } else {
                ChatRenameField(rename: rename, style: .body, context: context)
            }
        }
    }
}

/// The title's part of a chat's page, over the page's composer.
private struct TitleOverComposer: View {
    let context: ScreenContext
    let place: TitlePlace

    var body: some View {
        VStack {
            TitlePart(context: context, place: place)
            Composer(
                "Message", prompt: "Made up", text: .constant(""), onReturn: {},
                controls: { EmptyView() }, send: { EmptyView() })
        }
        .composerTakesTheKeyboard()
    }
}

/// The rename whose field `shell` draws in the chat's title, with a name
/// half typed. Its field leaves the keyboard alone. A field that loses it
/// with the name as it was closes, and with many tests opening windows at
/// once it could lose it before the test typed.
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

/// A view in a window far off every screen. It has no title bar: AppKit moves a
/// window that has one onto the screen.
@MainActor private final class ShownWindow {
    private let window: NSWindow
    private let host: NSView

    init(_ view: some View) {
        host = NSHostingView(rootView: view.frame(width: 1000, height: 700))
        window = NSWindow(
            contentRect: NSRect(x: -5000, y: -5000, width: 1000, height: 700),
            styleMask: [.borderless], backing: .buffered, defer: false)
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

    /// Whether what is typed goes into the message.
    var composerHasTheKeyboard: Bool { window.firstResponder is PlainTextView }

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

    private func seen(_ rename: ChatRename) -> String {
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

/// The page's window with the chat's name half typed, once the composer had
/// the keyboard and the field took it. The field itself leaves the keyboard
/// alone, as in `renameHalfTyped`.
@MainActor private func renameOverComposer(
    in context: ScreenContext, at place: TitlePlace
) async throws -> (ShownWindow, ChatRename) {
    let rename = try #require(context.rename(inTitleOf: chat))
    rename.tookTheKeyboard()
    rename.typed = "Tax inv"
    place.isShown = false
    let window = ShownWindow(TitleOverComposer(context: context, place: place))
    try await window.draws(rename, until: { window.composerHasTheKeyboard })
    place.isShown = true
    try await window.draws(
        rename, until: { !window.fields.isEmpty && !window.composerHasTheKeyboard })
    return (window, rename)
}

@MainActor @Test(.timeLimit(.minutes(2)))
func theRestOfANameStaysOutOfTheMessageWhenItsFieldGoes() async throws {
    let context = ShellWindow.picture(of: try renamingFrame()).context
    let place = TitlePlace()
    let (window, rename) = try await renameOverComposer(in: context, at: place)
    defer { window.close() }

    // To another place on the page, as a row goes to another folder.
    let first = try #require(window.fields.first)
    place.isBelow = true
    try await window.draws(
        rename, until: { window.fields.count == 1 && window.fields.first !== first })
    // Longer than the composer takes to get the keyboard.
    try await Task.sleep(for: .milliseconds(200))
    #expect(!window.composerHasTheKeyboard)

    // With its record, while the service's chats are read again.
    context.source.store.dropEverything()
    try await window.draws(rename, until: { window.fields.isEmpty })
    try await Task.sleep(for: .milliseconds(200))
    #expect(!window.composerHasTheKeyboard)
}

@MainActor @Test(.timeLimit(.minutes(2)))
func theOwnerGoesOnWithTheMessageOnceTheNameIsDone() async throws {
    let context = ShellWindow.picture(of: try renamingFrame()).context
    let (window, rename) = try await renameOverComposer(in: context, at: TitlePlace())
    defer { window.close() }
    rename.cancel()
    try await window.draws(rename, until: { window.composerHasTheKeyboard })
}
