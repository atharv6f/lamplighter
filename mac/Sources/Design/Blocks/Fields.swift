// The canvas's fields: one line, and a box of several lines. Each is a look
// put on SwiftUI's own text field or text editor, so typing, selection and
// VoiceOver are the Mac's own. The field the keyboard is in shows the Mac's
// focus ring, and Tab and Shift-Tab leave a box of several lines for the
// next or the last field, as they leave a one-line field; Option-Tab types
// a tab.

import AppKit

import SwiftUI
import Words

extension View {
    /// The look of a one-line field.
    public func fieldLook() -> some View {
        fieldLook(in: .ui(.size14Half, line: .line22))
    }

    /// The look of a one-line field for code, or for a name the app does
    /// not know, set in the mono typeface.
    public func monoFieldLook() -> some View {
        fieldLook(in: .mono(.size14Half, line: .line22))
    }

    private func fieldLook(in style: TextStyle) -> some View {
        textFieldStyle(.plain)
            .textStyle(style)
            .foregroundStyle(Palette.ink)
            .padding(.vertical, 8)
            .padding(.horizontal, 14)
            .frame(minHeight: 40)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
            .overlay(RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(Palette.line))
            .modifier(FocusRing())
    }

    /// The words in an empty one-line field, quieter than what the owner
    /// types, so an empty field does not look filled in. They are drawn over
    /// the field, which is given no prompt of its own: the field's own
    /// prompt takes the ink of typed text, and in dark mode the Mac draws
    /// it near white on the field's white.
    public func emptyWords(_ words: AppWords, isEmpty: Bool) -> some View {
        overlay(alignment: .leading) {
            if isEmpty {
                Text(verbatim: words.text)
                    .textStyle(.ui(.size14Half, line: .line22))
                    .foregroundStyle(Palette.ink3)
                    .lineLimit(1)
                    .padding(.horizontal, 14)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }

    /// The look of a box of several lines, tall enough for `lines` of them.
    public func textAreaLook(lines: Int = 3) -> some View {
        textStyle(.ui(.size14Half, line: .line23))
            .foregroundStyle(Palette.ink)
            .scrollContentBackground(.hidden)
            // A scroll bar that always shows takes its width from the text,
            // so the same words wrapped a word earlier on a Mac set to show
            // scroll bars always than on one that shows them only while
            // scrolling. With none, the text has the same width on every Mac.
            .scrollIndicators(.never)
            .frame(minHeight: CGFloat(lines) * LineHeight.line23.rawValue)
            .padding(.vertical, 10)
            .padding(.horizontal, 14)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
            .overlay(RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(Palette.line))
            .modifier(FocusRing())
            .onKeyPress(.tab, phases: .down) { press in
                tabLeaves(with: press.modifiers) ? .handled : .ignored
            }
    }
}

/// Moves the keyboard to the next field, or with Shift to the last one, as
/// Tab does in a one-line field. Option-Tab is left to the box, which types
/// a tab. Says whether the press was taken.
@MainActor func tabLeaves(with modifiers: EventModifiers) -> Bool {
    guard !modifiers.contains(.option), let window = NSApp.keyWindow else { return false }
    if modifiers.contains(.shift) {
        window.selectPreviousKeyView(nil)
    } else {
        window.selectNextKeyView(nil)
    }
    return true
}

/// The Mac's focus ring round a field while the keyboard is in it, just
/// outside the field's border.
struct FocusRing: ViewModifier {
    @FocusState private var focused: Bool

    func body(content: Content) -> some View {
        content
            .focused($focused)
            .overlay(
                RoundedRectangle(cornerRadius: Radius.r10 + 2)
                    .strokeBorder(Palette.focusRing, lineWidth: 3)
                    .padding(-3)
                    .opacity(focused ? 1 : 0)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            )
    }
}
