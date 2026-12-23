// What opens over a page with a composer, such as a menu or an open image,
// takes the keyboard from the composer's field while it is there, and gives
// it back as it goes. SwiftUI's own focus did not always move it off that
// AppKit view, so what was typed for a menu went into the message, and it
// never gives it back.

import AppKit
import SwiftUI

extension View {
    /// Takes the keyboard from the page's composer while this view is there,
    /// and gives it back after.
    public func takesTheKeyboardFromTheComposer() -> some View {
        background(KeyboardFromComposer())
    }
}

private struct KeyboardFromComposer: NSViewRepresentable {
    func makeNSView(context: Context) -> KeyboardFromComposerView { KeyboardFromComposerView() }

    func updateNSView(_ view: KeyboardFromComposerView, context: Context) {}
}

/// The view behind the one that opened, as large as it is.
final class KeyboardFromComposerView: NSView {
    /// The composer's field that had the keyboard before.
    private weak var composer: PlainTextView?

    override func viewWillMove(toWindow newWindow: NSWindow?) {
        if newWindow == nil { giveKeyboardBack() }
        super.viewWillMove(toWindow: newWindow)
    }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard let field = window?.firstResponder as? PlainTextView else { return }
        composer = field
        window?.makeFirstResponder(nil)
    }

    /// The owner goes on typing where they were. The composer takes the
    /// keyboard itself, as it does when its page opens: given to it here, it
    /// was lost again, since SwiftUI lets go of the focus after a view that
    /// had it is gone.
    private func giveKeyboardBack() {
        composer?.awaitsKeyboard = true
        composer?.takeAwaitedKeyboard()
        composer = nil
    }
}
