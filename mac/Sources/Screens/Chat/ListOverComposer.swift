// The place of a list that typing opens over a composer: what fits an "@", and
// the skills of a "/". It stands on the composer's top edge, so what is typed
// stays in sight, and has no more height than there is above.

import Design
import SwiftUI

/// Carries a list's card on the composer's top edge, where its part's host lays
/// it. The card gets the height it may take.
struct ListOverComposer<Card: View>: View {
    let width: CGFloat
    @ViewBuilder let card: Card

    var body: some View {
        // A line of no height. An alignment guide on the card would not reach
        // the composer through the part host.
        Color.clear
            .frame(width: width, height: 0)
            .overlay(alignment: .bottomLeading) {
                GeometryReader { line in
                    // A page that scrolls cuts off what runs out of its top,
                    // which is lower than the window's. In one that doesn't,
                    // this is the window's own.
                    let room = heightOfList(above: line.frame(in: .scrollView).minY)
                    card
                        .padding(.bottom, Space.blocks)
                        .frame(height: room, alignment: .bottomLeading)
                        .offset(y: -room)
                }
            }
    }
}

/// How tall a list may be over a composer whose top edge is this far under the
/// page's. In a window too low for a few rows it runs over, rather than show none.
func heightOfList(above edge: CGFloat) -> CGFloat { max(edge - Space.blocks, 160) }

/// A list's rows, which scroll when they are taller than their place, and keep
/// the highlighted one in sight.
struct ListOverComposerRows<Highlighted: Hashable, Rows: View>: View {
    /// The `id` of the row that Return picks.
    let highlighted: Highlighted?
    /// The space between two rows.
    var spacing: CGFloat = 0
    @ViewBuilder let rows: Rows

    var body: some View {
        ScrollViewReader { scroll in
            ViewThatFits(in: .vertical) {
                stack
                ScrollView { stack }
            }
            .onChange(of: highlighted) {
                if let highlighted { scroll.scrollTo(highlighted) }
            }
        }
    }

    private var stack: some View { VStack(alignment: .leading, spacing: spacing) { rows } }
}
