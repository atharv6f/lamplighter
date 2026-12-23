// What every set-up page shares: a heading, then what to do, in one column
// near the top of the window. There is no side menu yet.

import Core
import Design
import SwiftUI
import Words

/// One set-up page's frame around what it asks.
struct SetUpFrame<Content: View>: View {
    let heading: AppWords
    let content: Content

    init(_ heading: AppWords, @ViewBuilder content: () -> Content) {
        self.heading = heading
        self.content = content()
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Space.parts) {
                Phrase(heading, .setUpHeading)
                content
            }
            .frame(maxWidth: 560, alignment: .leading)
            .padding(.vertical, Space.page)
            .padding(.horizontal, Space.parts)
            // The column starts lower than a page's: nothing is above it.
            .padding(.top, Space.page)
            .frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize)
        .background(Palette.bg)
    }
}

/// One of a set-up page's few choices: its icon and its words on a wide row
/// that goes on to what it names.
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
    /// A set-up page's heading.
    static let setUpHeading = TextRole(.greeting, Palette.ink, heading: true)
    /// The words of a wide row.
    static let setUpRow = TextRole(.heading, Palette.ink)
    /// The words of a wide row that cannot be pressed yet.
    static let setUpRowOff = TextRole(.heading, Palette.ink3)
}
