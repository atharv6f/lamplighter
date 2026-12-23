// A text field that takes the keyboard as it opens, so the owner can type
// at once. SwiftUI's own focus request was lost on the Mac when the field
// opened in place of another page, or inside a menu that held the keys:
// the UI tests typed into Search after it was opened from the side menu,
// and into a chat's rename field, and the keys reached neither. So the
// field asks AppKit itself, once it is in the window.

import AppKit
import SwiftUI

extension View {
    /// The text field this is put on takes the keyboard as it appears.
    public func takesTheKeysAsItOpens() -> some View {
        background(KeysTaker())
    }
}

/// An empty view behind the field, which finds the field when it reaches
/// the window.
private struct KeysTaker: NSViewRepresentable {
    func makeNSView(context: Context) -> KeysTakerView { KeysTakerView() }
    func updateNSView(_ view: KeysTakerView, context: Context) {}
}

/// The view behind the field. It draws nothing and takes no click.
final class KeysTakerView: NSView {
    /// Whether the field took the keys: it takes them once, as it opens, and
    /// never again while it is open, so a click elsewhere is not undone.
    private var took = false

    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        guard window != nil, !took else { return }
        // The field in front of this view is laid out in the same pass as
        // it, so it is looked for once that pass is over.
        Task { @MainActor [weak self] in self?.takeTheKeys() }
    }

    private func takeTheKeys() {
        guard let window, let root = window.contentView else { return }
        let here = convert(bounds, to: nil)
        // The field and this view cover about the same place, but either can
        // be the larger: padding around a field makes this view larger, and a
        // fixed height can make it smaller than the field AppKit draws. So
        // either one's middle lies inside the other.
        let field = editableFields(in: root).first {
            let there = $0.convert($0.bounds, to: nil)
            return there.contains(middle(of: here)) || here.contains(middle(of: there))
        }
        guard let field else { return }
        took = window.makeFirstResponder(field)
    }
}

private func middle(of rect: CGRect) -> CGPoint {
    CGPoint(x: rect.midX, y: rect.midY)
}

/// Every field the owner can type in, at any depth under a view.
@MainActor private func editableFields(in view: NSView) -> [NSTextField] {
    view.subviews.flatMap { child -> [NSTextField] in
        let own = (child as? NSTextField).flatMap { $0.isEditable ? [$0] : nil } ?? []
        return own + editableFields(in: child)
    }
}
