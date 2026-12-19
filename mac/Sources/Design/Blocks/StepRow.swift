// One step of a run in a chat's list of steps: its number, the service's own
// fixed words for what the tool did, perhaps a size, and a chevron, since the
// row opens to the saved call and its result.

import SwiftUI

/// One step of a run.
public struct StepRow<What: View, Size: View>: View {
    let number: Int
    let what: What
    let size: Size
    let action: () -> Void

    /// The row: the step's number, what it did, perhaps its size, and what
    /// pressing it does.
    public init(
        _ number: Int,
        @ViewBuilder what: () -> What,
        @ViewBuilder size: () -> Size = { EmptyView() },
        action: @escaping () -> Void
    ) {
        self.number = number
        self.what = what()
        self.size = size()
        self.action = action
    }

    /// The row, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                Text(verbatim: "\(number)")
                    .monospacedDigit()
                    .role(.stepAside)
                    .frame(width: 14, alignment: .leading)
                what.role(.step).frame(maxWidth: .infinity, alignment: .leading)
                size.role(.stepAside)
                IconView(.chev, size: .size12).foregroundStyle(Palette.ink3)
            }
            .padding(.vertical, Space.inControl)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
