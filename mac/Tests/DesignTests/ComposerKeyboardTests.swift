// The composer takes the keyboard as its page opens, on the pages that ask for
// it: after the words already in it, once it is on, and never from a field the
// owner is typing in. What opens over the page has the keyboard until it goes.

import AppKit
import SwiftUI
import Testing

@testable import Design

/// What the test changes on the page.
@MainActor @Observable private final class PageState {
    var text = ""
    var isOn = true
    var showsComposer = true
    var showsMenu = false
    var namesAFolder = false
}

/// Another text of the page: a field, or a reply, which can only be read. It
/// is a text view of its own, because the text fields of all windows of a
/// program can share one that types for them: another test's field would take
/// the keyboard from this one.
private struct OtherText: NSViewRepresentable {
    let isEditable: Bool

    func makeNSView(context: Context) -> NSTextView {
        let view = NSTextView()
        view.isEditable = isEditable
        return view
    }

    func updateNSView(_ view: NSTextView, context: Context) {}
}

private struct Page: View {
    @Bindable var state: PageState

    var body: some View {
        VStack {
            if state.namesAFolder {
                NamingField(
                    .constant("Made up"), icon: .folder, label: "Made up", hint: "Made up",
                    onSave: {}, onCancel: {})
            }
            OtherText(isEditable: true).frame(height: 20)
            OtherText(isEditable: false).frame(height: 20)
            if state.showsComposer {
                Composer(
                    "Message", prompt: "Made up", text: $state.text, onReturn: {},
                    controls: { EmptyView() }, send: { EmptyView() }
                )
                .disabled(!state.isOn)
            }
        }
        .overlay {
            if state.showsMenu { PageMenu(close: {}) { Text(verbatim: "Made up") } }
        }
        .frame(width: 400, height: 300)
    }
}

/// A window that shows the page, far off every screen. It has no title bar:
/// AppKit moves a window that has one onto the screen.
@MainActor private func open(_ page: some View) -> NSWindow {
    let window = NSWindow(
        contentRect: CGRect(x: -5000, y: -5000, width: 400, height: 300), styleMask: [.borderless],
        backing: .buffered, defer: false)
    window.isReleasedWhenClosed = false
    window.contentView = NSHostingView(rootView: page)
    window.orderFrontRegardless()
    return window
}

/// Waits a while for the composer to have the keyboard, and gives its field.
@MainActor private func composer(in window: NSWindow) async throws -> PlainTextView? {
    for _ in 0..<20 {
        if let field = window.firstResponder as? PlainTextView { return field }
        try await Task.sleep(for: .milliseconds(50))
    }
    return nil
}

/// The page's other text of this kind.
@MainActor private func otherText(isEditable: Bool, under view: NSView?) -> NSTextView? {
    guard let view else { return nil }
    if let text = view as? NSTextView, !(text is PlainTextView), text.isEditable == isEditable {
        return text
    }
    for inner in view.subviews {
        if let found = otherText(isEditable: isEditable, under: inner) { return found }
    }
    return nil
}

@MainActor @Test func theOwnerTypesInTheComposerAsItsPageOpens() async throws {
    let state = PageState()
    state.text = "Made-up words"
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    let field = try #require(try await composer(in: window))
    field.insertText(", and more", replacementRange: field.selectedRange())
    #expect(state.text == "Made-up words, and more")
}

@MainActor @Test func aComposerUnderAPageToReadLeavesTheKeyboard() async throws {
    let window = open(Page(state: PageState()))
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) == nil)
}

@MainActor @Test func aComposerThatIsOffTakesTheKeyboardOnceItIsOn() async throws {
    let state = PageState()
    state.isOn = false
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) == nil)
    window.makeFirstResponder(nil)
    state.isOn = true
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func aFieldTheOwnerTypesInKeepsTheKeyboard() async throws {
    let state = PageState()
    state.showsComposer = false
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    window.layoutIfNeeded()
    let name = try #require(otherText(isEditable: true, under: window.contentView))
    window.makeFirstResponder(name)
    state.showsComposer = true
    #expect(try await composer(in: window) == nil)
    #expect(window.firstResponder === name)
    // It asks once: the field is left, and the keyboard stays where it went.
    window.makeFirstResponder(nil)
    state.text = "Made-up words"
    #expect(try await composer(in: window) == nil)
}

/// The page with a menu open over it, and the keyboard where the menu's
/// closing leaves it: AppKit hands it on to a text of the page.
@MainActor private func openMenu(
    over state: PageState, in window: NSWindow, handingTheKeyboardTo isEditable: Bool
) async throws -> NSTextView {
    state.showsMenu = true
    try await Task.sleep(for: .milliseconds(200))
    #expect(!(window.firstResponder is PlainTextView))
    let text = try #require(otherText(isEditable: isEditable, under: window.contentView))
    window.makeFirstResponder(text)
    return text
}

@MainActor @Test func whatIsTypedForAMenuStaysOutOfTheMessage() async throws {
    let window = NSWindow(
        contentRect: CGRect(x: 0, y: 0, width: 400, height: 300), styleMask: [.borderless],
        backing: .buffered, defer: false)
    let composer = PlainTextView(frame: CGRect(x: 0, y: 200, width: 400, height: 60))
    window.contentView?.addSubview(composer)
    window.makeFirstResponder(composer)
    window.contentView?.addSubview(KeyboardFromComposerView())
    try await Task.sleep(for: .milliseconds(50))
    #expect(window.firstResponder !== composer)
}

@MainActor @Test func theOwnerGoesOnTypingAfterAMenuCloses() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    _ = try await openMenu(over: state, in: window, handingTheKeyboardTo: false)
    state.showsMenu = false
    #expect(try await composer(in: window) != nil)

    // The menu's own focus can take the keyboard before its view is there.
    window.makeFirstResponder(nil)
    _ = try await openMenu(over: state, in: window, handingTheKeyboardTo: false)
    state.showsMenu = false
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func aFieldTheMenuOpenedKeepsTheKeyboard() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    let name = try await openMenu(over: state, in: window, handingTheKeyboardTo: true)
    state.showsMenu = false
    #expect(try await composer(in: window) == nil)
    #expect(window.firstResponder === name)
}

@MainActor @Test func theOwnerGoesOnTypingAfterNamingAFolder() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    state.namesAFolder = true
    try await Task.sleep(for: .milliseconds(200))
    #expect(!(window.firstResponder is PlainTextView))
    state.namesAFolder = false
    // The keyboard is nowhere once the field that had it is gone.
    window.makeFirstResponder(nil)
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func aMenuOverAPageToReadLeavesItsComposerAlone() async throws {
    let state = PageState()
    let window = open(Page(state: state))
    defer { window.orderOut(nil) }
    state.showsMenu = true
    try await Task.sleep(for: .milliseconds(200))
    state.showsMenu = false
    #expect(try await composer(in: window) == nil)
}
