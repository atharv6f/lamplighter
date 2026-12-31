// White tiles side by side in even columns, the tiles of one row as tall as
// the tallest of them: the skills, and what each job last found.

import Design
import SwiftUI

/// The tiles, as many to a row as asked.
struct TileGrid<Item: Identifiable, Tile: View>: View {
    let items: [Item]
    let columns: Int
    @ViewBuilder let tile: (Item) -> Tile

    var body: some View {
        // Not a lazy grid, whose tiles are each as tall as their own words.
        Grid(horizontalSpacing: Space.inCard, verticalSpacing: Space.inCard) {
            ForEach(rows, id: \.first?.id) { row in
                GridRow {
                    ForEach(row) { tile($0) }
                    // The last row keeps the columns' widths.
                    ForEach(row.count..<columns, id: \.self) { _ in
                        Color.clear.gridCellUnsizedAxes(.vertical)
                    }
                }
            }
        }
    }

    private var rows: [[Item]] {
        stride(from: 0, to: items.count, by: columns).map {
            Array(items[$0..<min($0 + columns, items.count)])
        }
    }
}

/// A tile that opens a page: its words from the top left on white, pressed
/// anywhere.
struct TileButton<Words: View>: View {
    let isOpen: Bool
    /// How tall the words' room is at least.
    var minHeight: CGFloat = 108
    let action: () -> Void
    @ViewBuilder let words: Words

    var body: some View {
        if isOpen {
            Button(action: action) {
                tile.contentShape(RoundedRectangle(cornerRadius: Radius.large))
            }
            .buttonStyle(.press(.card(radius: Radius.large)))
        } else {
            tile
        }
    }

    private var tile: some View {
        VStack(alignment: .leading, spacing: Space.related) { words }
            .multilineTextAlignment(.leading)
            .frame(
                maxWidth: .infinity, minHeight: minHeight, maxHeight: .infinity,
                alignment: .topLeading
            )
            .onWhiteSheet(padding: Space.cards)
    }
}
