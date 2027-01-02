// What opens beside a composer for a while, such as a menu, a question, an
// open image or the field for a chat's new name, takes the keyboard from the
// composer's field while it is there. SwiftUI's own focus did not always move
// it off that AppKit view, so what was typed for a menu went into the message.
// Once it closes, the page is as it opened: a composer that took the keyboard
// then takes it again.

import AppKit
import SwiftUI

extension View {
    /// Takes the keyboard from the page's composer while this view is there.
    /// `givesItBackWhen` is asked as the view goes. A field that only moves to
    /// another place says no: the owner is still typing in it, and the rest of
    /// a name would go into the message.
    public func takesTheKeyboardFromTheComposer(
        givesItBackWhen isDone: @escaping @MainActor () -> Bool = { true }
    ) -> some View {
        background(KeyboardFromComposer(isDone: isDone))
    }
}

/// Gives the keyboard to the composer of the page in the window the owner
/// works in, for a control beside it that begins something to type.
@MainActor public func typeInTheComposer() {
    NSApp.keyWindow?.contentView.flatMap(composerToTypeIn)?.awaitKeyboard()
}

private struct KeyboardFromComposer: NSViewRepresentable {
    let isDone: @MainActor () -> Bool

    func makeNSView(context: Context) -> KeyboardFromComposerView { KeyboardFromComposerView() }

    func updateNSView(_ view: KeyboardFromComposerView, context: Context) {
        view.isDone = isDone
    }
}

/// The view behind the one that opened.
final class KeyboardFromComposerView: NSView {
    /// Whether the composer gets the keyboard back as this view goes.
    var isDone: @MainActor () -> Bool = { true }

    /// What opened asks SwiftUI for the keyboard as it appears. That goes
    /// first: taken from the composer before it, the keyboard went to nobody,
    /// and Escape did not reach an open image.
    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        Task {
            guard let window, window.firstResponder is PlainTextView else { return }
            window.makeFirstResponder(nil)
        }
    }

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        if newWindow == nil, isDone() { giveTheComposerTheKeyboard(in: window) }
        super.viewWillMove(toWindow: newWindow)
    }
}

/// Gives the composer the keyboard once the view that is now leaving the window
/// is gone. The composer is looked for then, and not remembered from when the
/// view came: a menu's own focus may have taken the keyboard first. Something
/// else may still be open, such as the menu a new folder was named in. Then the
/// composer waits for that to close.
@MainActor func giveTheComposerTheKeyboard(in window: NSWindow?) {
    guard let page = window?.contentView else { return }
    Task {
        guard !isCovered(page) else { return }
        composerToTypeIn(under: page)?.awaitKeyboard()
    }
}

/// Whether something that keeps the keyboard from the composer is open.
@MainActor private func isCovered(_ view: NSView) -> Bool {
    view is KeyboardFromComposerView || view.subviews.contains { isCovered($0) }
}

/// The composer under a view whose page is opened to write on.
@MainActor private func composerToTypeIn(under view: NSView) -> PlainTextView? {
    if let field = view as? PlainTextView { return field.takesKeyboard ? field : nil }
    for inner in view.subviews {
        if let field = composerToTypeIn(under: inner) { return field }
    }
    return nil
}
