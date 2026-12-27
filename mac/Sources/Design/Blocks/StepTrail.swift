// Where the owner is in something done in a few steps: a round mark and a
// name for each step, the ones done with a tick.

import SwiftUI
import Words

/// The steps in a line, and the one the owner is at.
public struct StepTrail: View {
    let steps: [AppWords]
    let current: Int

    /// The steps by name, and the place of the one the owner is at, from 0.
    public init(_ steps: [AppWords], at current: Int) {
        self.steps = steps
        self.current = current
    }

    /// The marks and names, a short line between each two.
    public var body: some View {
        HStack(spacing: Space.blocks) {
            ForEach(steps.indices, id: \.self) { index in
                if index > 0 {
                    Rectangle().fill(Palette.soft).frame(width: 40, height: 1)
                }
                HStack(spacing: Space.related) {
                    mark(index)
                    Text(verbatim: steps[index].text)
                        .textStyle(index == current ? .body.semibold : .body)
                        .foregroundStyle(index > current ? Palette.ink3 : Palette.ink)
                        .fixedSize()
                }
                // One element per step, read as text: without the trait it
                // has no role, which VoiceOver cannot name.
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Text(verbatim: steps[index].text))
                .accessibilityAddTraits(
                    index == current ? [.isStaticText, .isSelected] : .isStaticText)
            }
        }
    }

    @ViewBuilder private func mark(_ index: Int) -> some View {
        let number = Text(verbatim: "\(index + 1)").textStyle(.small.semibold)
        Group {
            if index < current {
                IconView(.check, size: .size12)
                    .foregroundStyle(Palette.white)
                    .frame(width: 22, height: 22)
                    .background(Circle().fill(Palette.teal))
            } else if index == current {
                number
                    .foregroundStyle(Palette.white)
                    .frame(width: 22, height: 22)
                    .background(Circle().fill(Palette.teal))
            } else {
                number
                    .foregroundStyle(Palette.ink3)
                    .frame(width: 22, height: 22)
                    .overlay(Circle().strokeBorder(Palette.soft))
            }
        }
    }
}
