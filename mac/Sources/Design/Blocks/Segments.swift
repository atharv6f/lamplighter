// A row of a few choices of which one always holds, such as whose key is
// typed. Each choice is as wide as the others, so the row reads as one
// control.

import SwiftUI
import Words

/// A few choices side by side, one of them picked.
public struct Segments<Value: Hashable>: View {
    let name: AppWords
    let choices: [(value: Value, words: AppWords)]
    let picked: Value
    let inset: CGFloat
    let pick: (Value) -> Void

    /// The row, called `name` by VoiceOver, its choices, the one picked,
    /// the room at each side of a choice's words, and what picking one does.
    public init(
        _ name: AppWords, choices: [(value: Value, words: AppWords)], picked: Value,
        inset: CGFloat = Space.blocks, pick: @escaping (Value) -> Void
    ) {
        self.name = name
        self.choices = choices
        self.picked = picked
        self.inset = inset
        self.pick = pick
    }

    /// The choices on one ground, the picked one raised.
    public var body: some View {
        HStack(spacing: Space.inControl) {
            ForEach(choices, id: \.value) { choice in
                let isPicked = choice.value == picked
                Button {
                    pick(choice.value)
                } label: {
                    Text(verbatim: choice.words.text)
                        .textStyle(.body)
                        .foregroundStyle(isPicked ? Palette.ink : Palette.ink2)
                        .lineLimit(1)
                        .padding(.horizontal, inset)
                        .frame(maxWidth: .infinity, minHeight: 32)
                        .background { if isPicked { raised } }
                        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
                }
                .buttonStyle(.press(.mark(radius: Radius.small)))
                .accessibilityAddTraits(isPicked ? .isSelected : [])
                // In a menu, the arrow keys reach it too.
                .menuChoice { pick(choice.value) }
            }
        }
        .padding(Space.inControl)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
        .accessibilityElement(children: .contain)
        .accessibilityLabel(Text(verbatim: name.text))
    }

    private var raised: some View {
        RoundedRectangle(cornerRadius: Radius.small).fill(Palette.segment).dropShadow(.card)
    }
}
