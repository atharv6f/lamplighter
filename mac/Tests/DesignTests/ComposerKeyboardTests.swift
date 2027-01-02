// The composer takes the keyboard as its page opens, on the pages that ask for
// it: after the words already in it, once it is on, and never from a field the
// owner is typing in. What opens over the page has the keyboard until it goes,
// and so has the box an earlier message is changed in.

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
    var showsQuestion = false
    var namesAFolder = false
    var changesAMessage = false
    var change = ""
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
                    onSave: {}, onCancel: {}
                )
                // Off, so that it takes no keys itself: it could take them from
                // the field of another test's window, as `OtherText` says.
                .disabled(true)
            }
            if state.changesAMessage {
                MessageBox("Your message", text: $state.change, onReturn: {}) {
                    EmptyView()
                } note: {
                    EmptyView()
                } choice: {
                    EmptyView()
                } buttons: {
                    EmptyView()
                }
                .takesTheKeyboardWhileOpen()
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
            if state.showsQuestion {
                PageQuestion(close: {}) {
                    Text(verbatim: "Made up?")
                } line: {
                    Text(verbatim: "Made up")
                } actions: {
                    EmptyView()
                }
            }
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

/// Waits for the page to come to this, and says whether it did. A busy Mac,
/// running every test at once, may take many seconds to draw what changed.
@MainActor private func comes(_ window: NSWindow, to holds: () -> Bool) async throws -> Bool {
    let end = ContinuousClock.now + .seconds(50)
    while !holds() {
        guard ContinuousClock.now < end else { return false }
        window.contentView?.layoutSubtreeIfNeeded()
        try await Task.sleep(for: .milliseconds(20))
    }
    return true
}

/// Waits for the composer to have the keyboard, and gives its field.
@MainActor private func composer(in window: NSWindow) async throws -> PlainTextView? {
    _ = try await comes(window) { window.firstResponder is PlainTextView }
    return window.firstResponder as? PlainTextView
}

/// Whether the composer takes the keyboard after all, given a while to.
@MainActor private func composerTakesTheKeyboard(in window: NSWindow) async throws -> Bool {
    for _ in 0..<20 {
        window.contentView?.layoutSubtreeIfNeeded()
        if window.firstResponder is PlainTextView { return true }
        try await Task.sleep(for: .milliseconds(50))
    }
    return false
}

/// How many things that take the keyboard from the composer are open.
@MainActor private func covers(under view: NSView?) -> Int {
    guard let view else { return 0 }
    return (view is KeyboardFromComposerView ? 1 : 0)
        + view.subviews.reduce(0) { $0 + covers(under: $1) }
}

/// Waits for the menu to open over the page and to have the keyboard, which
/// SwiftUI gives to the view that holds the whole page. The composer may lose
/// it some time before that. What a test gave the keyboard to in between would
/// lose it to the menu.
@MainActor private func theMenuOpens(over state: PageState, in window: NSWindow) async throws {
    state.showsMenu = true
    #expect(
        try await comes(window) {
            covers(under: window.contentView) == 1 && window.firstResponder === window.contentView
        })
}

/// Waits for the menu to be gone.
@MainActor private func theMenuCloses(over state: PageState, in window: NSWindow) async throws {
    state.showsMenu = false
    #expect(try await comes(window) { covers(under: window.contentView) == 0 })
}

@MainActor @Test func whatIsTypedOverAQuestionStaysOutOfTheMessage() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    state.showsQuestion = true
    #expect(
        try await comes(window) {
            covers(under: window.contentView) == 1 && !(window.firstResponder is PlainTextView)
        })
    state.showsQuestion = false
    #expect(try await composer(in: window) != nil)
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
    #expect(try await !composerTakesTheKeyboard(in: window))
}

@MainActor @Test func aComposerThatIsOffTakesTheKeyboardOnceItIsOn() async throws {
    let state = PageState()
    state.isOn = false
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await !composerTakesTheKeyboard(in: window))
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
    #expect(try await !composerTakesTheKeyboard(in: window))
    #expect(window.firstResponder === name)
    // It asks once: the field is left, and the keyboard stays where it went.
    window.makeFirstResponder(nil)
    state.text = "Made-up words"
    #expect(try await !composerTakesTheKeyboard(in: window))
}

/// The page with a menu open over it, and the keyboard where the menu's
/// closing leaves it: AppKit hands it on to a text of the page.
@MainActor private func openMenu(
    over state: PageState, in window: NSWindow, handingTheKeyboardTo isEditable: Bool
) async throws -> NSTextView {
    try await theMenuOpens(over: state, in: window)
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
    #expect(try await comes(window) { window.firstResponder !== composer })
}

@MainActor @Test func theOwnerGoesOnTypingAfterAMenuCloses() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    _ = try await openMenu(over: state, in: window, handingTheKeyboardTo: false)
    try await theMenuCloses(over: state, in: window)
    #expect(try await composer(in: window) != nil)

    // The menu's own focus can take the keyboard before its view is there.
    window.makeFirstResponder(nil)
    _ = try await openMenu(over: state, in: window, handingTheKeyboardTo: false)
    try await theMenuCloses(over: state, in: window)
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func aFieldTheMenuOpenedKeepsTheKeyboard() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    let name = try await openMenu(over: state, in: window, handingTheKeyboardTo: true)
    try await theMenuCloses(over: state, in: window)
    #expect(try await !composerTakesTheKeyboard(in: window))
    #expect(window.firstResponder === name)
}

@MainActor @Test func theOwnerGoesOnTypingAfterNamingAFolder() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    state.namesAFolder = true
    #expect(
        try await comes(window) {
            covers(under: window.contentView) == 1 && !(window.firstResponder is PlainTextView)
        })
    state.namesAFolder = false
    #expect(try await comes(window) { covers(under: window.contentView) == 0 })
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func theMenuAFolderWasNamedInKeepsTheKeyboard() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await composer(in: window) != nil)
    try await theMenuOpens(over: state, in: window)
    state.namesAFolder = true
    #expect(try await comes(window) { covers(under: window.contentView) == 2 })
    state.namesAFolder = false
    #expect(try await comes(window) { covers(under: window.contentView) == 1 })
    #expect(try await !composerTakesTheKeyboard(in: window))
    try await theMenuCloses(over: state, in: window)
    #expect(try await composer(in: window) != nil)
}

@MainActor @Test func aMenuOverAPageToReadLeavesItsComposerAlone() async throws {
    let state = PageState()
    let window = open(Page(state: state))
    defer { window.orderOut(nil) }
    try await theMenuOpens(over: state, in: window)
    try await theMenuCloses(over: state, in: window)
    #expect(try await !composerTakesTheKeyboard(in: window))
}

/// Waits for the owner to be typing in the box a message is changed in, or in
/// the composer, and gives that field.
@MainActor private func field(
    _ isTheBox: Bool, hasTheKeyboardIn window: NSWindow
) async throws -> PlainTextView? {
    func typedIn() -> PlainTextView? {
        let field = window.firstResponder as? PlainTextView
        return field?.opensBesideTheComposer == isTheBox ? field : nil
    }
    _ = try await comes(window) { typedIn() != nil }
    return typedIn()
}

@MainActor @Test func theOwnerTypesInAMessageAsSoonAsTheyChangeIt() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    #expect(try await field(false, hasTheKeyboardIn: window) != nil)
    state.changesAMessage = true
    let box = try #require(try await field(true, hasTheKeyboardIn: window))
    box.insertText("Made-up words", replacementRange: box.selectedRange())
    #expect(state.change == "Made-up words")
    #expect(state.text == "")
    // Sent or put away, it gives the keyboard back.
    state.changesAMessage = false
    #expect(try await field(false, hasTheKeyboardIn: window) != nil)
}

@MainActor @Test func aMessageBeingChangedTakesTheKeyboardOnlyAsItOpens() async throws {
    let state = PageState()
    let window = open(Page(state: state).composerTakesTheKeyboard())
    defer { window.orderOut(nil) }
    let composer = try #require(try await field(false, hasTheKeyboardIn: window))
    state.changesAMessage = true
    let box = try #require(try await field(true, hasTheKeyboardIn: window))
    // The owner clicks into the composer, and the page asks for the box again.
    window.makeFirstResponder(composer)
    box.awaitKeyboard()
    for _ in 0..<20 { try await Task.sleep(for: .milliseconds(20)) }
    #expect(window.firstResponder === composer)
}
