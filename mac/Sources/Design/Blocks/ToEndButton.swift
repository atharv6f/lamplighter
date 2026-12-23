// The round arrow over the foot of a chat's talk, for an owner who scrolled
// up: more may have come below, and one press goes there.

import SwiftUI
import Words

/// The way back to the end of the talk.
public struct ToEndButton: View {
    /// How wide and how high the round is.
    static let side: CGFloat = 32

    let words: AppWords
    let action: () -> Void

    /// The arrow, the words VoiceOver and the tooltip say for it, and what
    /// pressing it does.
    public init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    /// The arrow on its round.
    public var body: some View {
        Button(action: action) {
            // The size and the shape belong to the label, so that a press
            // anywhere on the round counts, not only one on the arrow.
            IconView(.toEnd, size: .size14)
                .foregroundStyle(Palette.ink2)
                .frame(width: Self.side, height: Self.side)
                .contentShape(Circle())
        }
        .buttonStyle(.press(.mark(radius: Self.side / 2)))
        // It lies over the talk's words, so it has a ground of its own.
        .background(Circle().fill(Palette.bg))
        .overlay(Circle().strokeBorder(Palette.line).allowsHitTesting(false))
        .accessibilityLabel(Text(verbatim: words.text))
        .help(Text(verbatim: words.text))
    }
}
