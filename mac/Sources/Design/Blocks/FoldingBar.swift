// The bar over something open: its title, its buttons, and perhaps the one
// that closes it. In a narrow place the buttons stand under the title, so
// that none of them is cut off. One layout does both, so an open menu stays
// open when the window's width changes.

import SwiftUI

/// A title, a group of buttons, and perhaps a last button, given in that
/// order. The last stays at the top right.
public struct FoldingBar: Layout {
    /// How much of a longer title must show beside the buttons, besides what
    /// stands by it and can't shrink, such as a button of its own.
    private static let leastTitle: CGFloat = 120

    /// The bar.
    public init() {}

    /// How wide the three are, and whether the buttons stand on a line of
    /// their own.
    private struct Parts {
        let title: CGFloat
        let buttons: CGSize
        let last: CGSize
        let folds: Bool
    }

    /// As wide as is offered, and no less than its widest line needs.
    public func sizeThatFits(
        proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) -> CGSize {
        let parts = parts(of: subviews, in: proposal.width)
        let title = subviews[0].sizeThatFits(ProposedViewSize(width: parts.title, height: nil))
        let top = max(title.height, parts.last.height)
        let last = parts.title + gap(parts.last.width)
        guard parts.folds else {
            return CGSize(
                width: last + gap(parts.buttons.width), height: max(top, parts.buttons.height))
        }
        return CGSize(
            width: max(last, parts.buttons.width),
            height: top + Space.related + parts.buttons.height)
    }

    /// Puts the title at the left and the buttons at the right.
    public func placeSubviews(
        in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
    ) {
        let parts = parts(of: subviews, in: bounds.width)
        let foot = parts.folds ? Space.related + parts.buttons.height : 0
        let middle = bounds.minY + (bounds.height - foot) / 2
        subviews[0].place(
            at: CGPoint(x: bounds.minX, y: middle), anchor: .leading,
            proposal: ProposedViewSize(width: parts.title, height: nil))
        if subviews.count > 2 {
            subviews[2].place(
                at: CGPoint(x: bounds.maxX, y: middle), anchor: .trailing,
                proposal: ProposedViewSize(parts.last))
        }
        let place =
            parts.folds
            ? CGPoint(x: bounds.maxX, y: bounds.maxY - parts.buttons.height / 2)
            : CGPoint(x: bounds.maxX - gap(parts.last.width), y: middle)
        subviews[1].place(
            at: place, anchor: .trailing, proposal: ProposedViewSize(parts.buttons))
    }

    private func parts(of subviews: Subviews, in room: CGFloat?) -> Parts {
        let liked = subviews[0].sizeThatFits(.unspecified).width
        let buttons = subviews[1].sizeThatFits(.unspecified)
        let last = subviews.count > 2 ? subviews[2].sizeThatFits(.unspecified) : .zero
        let least = subviews[0].sizeThatFits(.zero).width
        let beside = gap(buttons.width) + gap(last.width)
        guard let room else {
            return Parts(title: liked, buttons: buttons, last: last, folds: false)
        }
        let shown = min(liked, least + Self.leastTitle)
        let folds = buttons.width > 0 && shown + beside > room
        let left = room - (folds ? gap(last.width) : beside)
        return Parts(title: max(least, left), buttons: buttons, last: last, folds: folds)
    }

    /// The room a part takes beside another: none when it isn't there.
    private func gap(_ width: CGFloat) -> CGFloat { width > 0 ? width + Space.inCard : 0 }
}
