// The field that names a new thing in place of its row in a list, as the
// canvas draws the new folder's in the side menu: the row's icon, a one-line
// field with a strong border, and a quiet line under it that says how to save
// or cancel. Return saves the name as typed, and Escape cancels. The field
// takes the keyboard when it appears, asking AppKit itself: SwiftUI's focus
// request was lost when the field opened inside the chat's menu, which
// holds the keys, and the owner's typing went nowhere.

import SwiftUI
import Words

/// A field that names a new thing, in a list's place for its row.
public struct NamingField: View {
    @Binding var name: String
    let icon: Icon
    let label: AppWords
    let hint: AppWords
    let save: () -> Void
    let cancel: () -> Void

    /// The field for `name`, beside the row's `icon`. `label` is what
    /// VoiceOver says of the field, and `hint` the line under it.
    public init(
        _ name: Binding<String>, icon: Icon, label: AppWords, hint: AppWords,
        onSave save: @escaping () -> Void, onCancel cancel: @escaping () -> Void
    ) {
        _name = name
        self.icon = icon
        self.label = label
        self.hint = hint
        self.save = save
        self.cancel = cancel
    }

    /// The icon and the field, then the hint.
    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: Space.blocks) {
                IconView(icon, size: .size16).foregroundStyle(Palette.ink)
                field
            }
            .padding(.vertical, Space.inControl)
            .padding(.leading, Space.blocks)
            .padding(.trailing, Space.related)
            Phrase(hint, .namingHint)
                .padding(.leading, Space.parts)
                .padding(.trailing, Space.blocks)
                .padding(.bottom, Space.related)
        }
    }

    private var field: some View {
        TextField(text: $name) { Text(verbatim: label.text) }
            .textFieldStyle(.plain)
            .labelsHidden()
            .textStyle(.body)
            // One line of its text tall, with the text at the top. Left to
            // itself the field is sometimes two points taller, grown at its
            // foot, as the focus it takes on appearing lands before or after
            // a picture is drawn; at the top, the words sit still either way.
            .frame(height: 20, alignment: .top)
            .foregroundStyle(Palette.ink)
            .padding(.vertical, Space.inControl)
            .padding(.horizontal, Space.related)
            .background(RoundedRectangle(cornerRadius: Radius.small).fill(Palette.sheet))
            .overlay(
                RoundedRectangle(cornerRadius: Radius.small).strokeBorder(
                    Palette.ink, lineWidth: 1.5)
            )
            .takesTheKeysAsItOpens()
            .accessibilityLabel(Text(verbatim: label.text))
            .onSubmit(save)
            .onExitCommand(perform: cancel)
            .takesTheKeyboardFromTheComposer()
    }
}

extension TextRole {
    /// The quiet line under a naming field that says how to save or cancel.
    static let namingHint = TextRole(.small, Palette.ink3)
}
