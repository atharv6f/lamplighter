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
        fieldLook(in: .body)
    }

    /// The look of a one-line field for code, or for a name the app does
    /// not know, set in the mono typeface.
    public func monoFieldLook() -> some View {
        fieldLook(in: .code)
    }

    private func fieldLook(in style: TextStyle) -> some View {
        textFieldStyle(.plain)
            .textStyle(style)
            .foregroundStyle(Palette.ink)
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.inCard)
            .frame(minHeight: 40)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.sheet))
            .overlay(fieldBorder)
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
                    .textStyle(.body)
                    .foregroundStyle(Palette.ink3)
                    .lineLimit(1)
                    .padding(.horizontal, Space.inCard)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
    }

    /// The look of a box of several lines, tall enough for `lines` of them.
    public func textAreaLook(lines: Int = 3) -> some View {
        textStyle(.body)
            .foregroundStyle(Palette.ink)
            .scrollContentBackground(.hidden)
            // A scroll bar that always shows takes its width from the text,
            // so the same words wrapped a word earlier on a Mac set to show
            // scroll bars always than on one that shows them only while
            // scrolling. With none, the text has the same width on every Mac.
            .scrollIndicators(.never)
            .frame(minHeight: CGFloat(lines) * TextStyle.body.lineHeight)
            .padding(.vertical, Space.blocks)
            .padding(.horizontal, Space.inCard)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.sheet))
            .overlay(fieldBorder)
            .modifier(FocusRing())
            .onKeyPress(.tab, phases: .down) { press in
                tabLeaves(with: press.modifiers) ? .handled : .ignored
            }
    }
}

/// The line round a field. Clicks go through it: it took one on the exact
/// middle of a one-line field, which then did not get the keyboard.
@MainActor private var fieldBorder: some View {
    RoundedRectangle(cornerRadius: Radius.control)
        .strokeBorder(Palette.line)
        .allowsHitTesting(false)
}

extension View {
    /// A field opened by a press asks for the keyboard for a short while, until
    /// `focus` says it has it. Asked for once as the field appeared, the
    /// keyboard stayed where it was: the window gives it only to a field it
    /// already holds, and the field may not be there yet.
    public func takesTheKeyboard(_ focus: FocusState<Bool>.Binding) -> some View {
        task {
            for _ in 0..<20 where !focus.wrappedValue {
                focus.wrappedValue = true
                // Cancelled, the field has left the window.
                do { try await Task.sleep(for: .milliseconds(50)) } catch { return }
            }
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
/// outside the field's border. A click anywhere in the box puts the keyboard
/// in the field: the Mac's own field is only as tall as its text, and takes
/// no click outside it.
struct FocusRing: ViewModifier {
    @FocusState private var focused: Bool

    func body(content: Content) -> some View {
        content
            .focused($focused)
            .contentShape(Rectangle())
            // Beside the field's own clicks, which place the cursor.
            .simultaneousGesture(TapGesture().onEnded { focused = true })
            .overlay(
                RoundedRectangle(cornerRadius: Radius.control + 2)
                    .strokeBorder(Palette.focusRing, lineWidth: 3)
                    .padding(-3)
                    .opacity(focused ? 1 : 0)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            )
    }
}
