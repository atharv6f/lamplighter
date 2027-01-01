// The wide row that starts a sign-in, on the sheet that adds an account.

import Core
import Design
import SwiftUI
import Words

/// One of a few choices: its icon and its words on a wide row that goes on to
/// what it names.
struct SetUpRow: View {
    let icon: Icon
    let words: AppWords
    let action: () -> Void
    @Environment(\.isEnabled) private var isEnabled

    init(_ icon: Icon, _ words: AppWords, action: @escaping () -> Void) {
        self.icon = icon
        self.words = words
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                IconView(icon, size: .size17).foregroundStyle(Palette.ink2)
                Phrase(words, isEnabled ? .setUpRow : .setUpRowOff)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Chevron()
            }
            .padding(Space.inCard)
            .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.card)))
    }
}

extension TextRole {
    /// The words of a wide row.
    static let setUpRow = TextRole(.heading, Palette.ink)
    /// The words of a wide row that cannot be pressed yet.
    static let setUpRowOff = TextRole(.heading, Palette.ink3)
}
