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
}

/// Another field of the page. It is a text view of its own, because the
/// text fields of all windows of a program can share one that types for them:
/// another test's field would take the keyboard from this one.
private struct NameField: NSViewRepresentable {
    func makeNSView(context: Context) -> NSTextView { NSTextView() }

    func updateNSView(_ view: NSTextView, context: Context) {}
}

private struct Page: View {
    @Bindable var state: PageState

    var body: some View {
        VStack {
            NameField().frame(height: 20)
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

/// A window that shows the page, far off every screen.
@MainActor private func open(_ page: some View) -> NSWindow {
    let window = NSWindow(
        contentRect: CGRect(x: -5000, y: -5000, width: 400, height: 300), styleMask: [.titled],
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

/// The first view of a kind under this one.
@MainActor private func first<Kind: NSView>(_ kind: Kind.Type, under view: NSView?) -> Kind? {
    guard let view else { return nil }
    if let found = view as? Kind { return found }
    for inner in view.subviews {
        if let found = first(kind, under: inner) { return found }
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
    let name = try #require(first(NSTextView.self, under: window.contentView))
    window.makeFirstResponder(name)
    state.showsComposer = true
    #expect(try await composer(in: window) == nil)
    #expect(window.firstResponder === name)
    // It asks once: the field is left, and the keyboard stays where it went.
    window.makeFirstResponder(nil)
    state.text = "Made-up words"
    #expect(try await composer(in: window) == nil)
}

@MainActor @Test func whatOpensOverThePageHasTheKeyboardUntilItGoes() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    state.showsMenu = true
    try await Task.sleep(for: .milliseconds(200))
    #expect(!(window.firstResponder is PlainTextView))
    state.showsMenu = false
    #expect(try await composer(in: window) != nil)
}
