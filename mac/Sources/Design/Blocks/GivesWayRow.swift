// Parts side by side, where the ones before the last give way: a stack gives
// its first parts their most, also when the last then has less than it needs
// and is cut off at the window's edge.

import SwiftUI

/// Parts side by side from the left, each as tall as it is. The last has at
/// least the width it needs, and all that is left over.
public struct GivesWayRow: Layout {
    /// The row. It takes its parts as a stack does.
    public init() {}

    /// As wide as is offered, and no less than its parts can be.
    public func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ())
        -> CGSize
    {
        let widths = widths(of: subviews, in: proposal.width)
        let heights = zip(subviews, widths).map { part, width in
            part.sizeThatFits(ProposedViewSize(width: width, height: proposal.height)).height
        }
        return CGSize(width: widths.reduce(0, +), height: heights.max() ?? 0)
    }

    /// Puts the parts side by side, along the top.
    public func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        var left = bounds.minX
        // One part that takes more than the row is given makes the row taller. The
        // others keep to what was given, so they still end at the window's foot.
        let height = min(bounds.height, proposal.height ?? bounds.height)
        for (part, width) in zip(subviews, widths(of: subviews, in: bounds.width)) {
            part.place(
                at: CGPoint(x: left, y: bounds.minY), anchor: .topLeading,
                proposal: ProposedViewSize(width: width, height: height))
            left += width
        }
    }

    /// How wide each part is. With no width given, each is as it likes.
    private func widths(of parts: Subviews, in room: CGFloat?) -> [CGFloat] {
        guard let room else { return parts.map { $0.sizeThatFits(.unspecified).width } }
        let least = parts.map { $0.sizeThatFits(.zero).width }
        var left = room
        var needed = least.reduce(0, +)
        return parts.indices.map { index in
            needed -= least[index]
            let isLast = index == parts.count - 1
            let most =
                isLast ? .infinity : parts[index].sizeThatFits(.infinity).width
            let width = max(least[index], min(most, left - needed))
            left -= width
            return width
        }
    }
}

extension View {
    /// At least this wide, and wider when what is in it needs more. A frame
    /// with a least width would hide that need, and cut the rest off.
    public func needs(width: CGFloat) -> some View {
        VStack(spacing: 0) {
            Color.clear.frame(width: width, height: 0)
            self
        }
    }
}
