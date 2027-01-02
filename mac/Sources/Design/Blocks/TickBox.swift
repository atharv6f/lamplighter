// The canvas's tick box: a small square that fills and holds a tick while its
// choice is on. The row around it is the control, so the box says nothing to
// VoiceOver by itself.

import SwiftUI

/// The box beside a choice of its own.
public struct TickBox: View {
    /// How wide and high it is.
    public static let side: CGFloat = 18
    let isTicked: Bool

    /// The box, ticked or empty.
    public init(isTicked: Bool) {
        self.isTicked = isTicked
    }

    /// The square, and the tick in it.
    public var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.small)
        shape
            .fill(isTicked ? Palette.teal : Palette.sheet)
            .overlay(shape.strokeBorder(isTicked ? Palette.teal : Palette.ink3))
            .overlay {
                if isTicked { IconView(.check, size: .size13).foregroundStyle(Palette.sheet) }
            }
            .frame(width: Self.side, height: Self.side)
            .accessibilityHidden(true)
    }
}
