// How much of something is done or used: a thin track, filled from the left.
// The canvas draws it for a limit that is partly used, and the design adds it
// for a long step such as a model's download. A screen that offers "Stop"
// hands that control in to sit at the bar's right.

import SwiftUI

/// A thin bar, filled from the left by the part done.
public struct ProgressBar<Trailing: View>: View {
    let part: Double
    let trailing: Trailing

    /// The bar for `part`, from 0 to 1, with perhaps a control at its right.
    public init(_ part: Double, @ViewBuilder trailing: () -> Trailing = { EmptyView() }) {
        self.part = part
        self.trailing = trailing()
    }

    /// The track and its fill, then the control.
    public var body: some View {
        HStack(spacing: Space.inCard) {
            Capsule()
                .fill(Palette.line2)
                .frame(height: 6)
                .overlay(alignment: .leading) {
                    GeometryReader { space in
                        Capsule()
                            .fill(Palette.teal)
                            .frame(width: space.size.width * Self.shownPart(part))
                    }
                }
                .clipShape(Capsule())
                // Read as the Mac's own progress bar, which says how far it
                // is: shapes alone made an element with no role.
                .accessibilityRepresentation { ProgressView(value: Self.shownPart(part)) }
            trailing
        }
    }

    /// The part drawn: never less than a sliver, so a bar that has started
    /// does not look empty, and never past the end, whatever the screen hands
    /// in. A part that is not a number draws as the sliver.
    static func shownPart(_ part: Double) -> Double {
        guard part.isFinite else { return least }
        return min(1, max(least, part))
    }

    /// The canvas's sliver: 2 parts in 100.
    static var least: Double { 0.02 }
}
