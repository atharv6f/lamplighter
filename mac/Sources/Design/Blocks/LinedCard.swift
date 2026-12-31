// A white card in a fine border, with a rule between its rows, and the row
// most of them hold: a tile, a title with a line under it, and what is at
// its right.

import SwiftUI

/// A white card of rows in a fine border.
public struct LinedCard<Rows: View>: View {
    let rows: Rows

    /// The card of the rows handed in. Each row brings its own room.
    public init(@ViewBuilder rows: () -> Rows) {
        self.rows = rows()
    }

    /// The rows, one under another.
    public var body: some View {
        let shape = RoundedRectangle(cornerRadius: Radius.card)
        Group(subviews: rows) { rows in
            VStack(alignment: .leading, spacing: 0) {
                ForEach(rows) { row in
                    row
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .overlay(alignment: .top) {
                            if row.id != rows.first?.id {
                                Rectangle().fill(Palette.line).frame(height: 1)
                            }
                        }
                }
            }
        }
        .background(shape.fill(Palette.sheet))
        .clipShape(shape)
        .overlay(shape.strokeBorder(Palette.line2))
    }
}

/// A white card that stands under an answer in a chat, for one thing it made
/// or changed: a tile row, or a picture of the thing over its name.
public struct AnswerCard<Row: View>: View {
    let row: Row

    /// The card of the row handed in.
    public init(@ViewBuilder row: () -> Row) {
        self.row = row()
    }

    /// The row on its card.
    public var body: some View {
        row.background(
            RoundedRectangle(cornerRadius: Radius.large).fill(Palette.sheet).dropShadow(.card))
    }
}

/// One row of a lined card. The title and the line are views, so either can
/// be a record's text.
public struct TileRow<Mark: View, Title: View, Detail: View, Trailing: View>: View {
    let mark: Mark
    let title: Title
    let detail: Detail
    let trailing: Trailing

    /// The row, with its tile or dot, and perhaps something at its right.
    public init(
        @ViewBuilder mark: () -> Mark, @ViewBuilder title: () -> Title,
        @ViewBuilder detail: () -> Detail = { EmptyView() },
        @ViewBuilder trailing: () -> Trailing = { EmptyView() }
    ) {
        self.mark = mark()
        self.title = title()
        self.detail = detail()
        self.trailing = trailing()
    }

    /// The row.
    public var body: some View {
        HStack(spacing: Space.inCard) {
            mark
            VStack(alignment: .leading, spacing: Space.inControl) {
                title.role(.itemTitle)
                detail.role(.itemDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing
        }
        .padding(Space.inCard)
        .contentShape(Rectangle())
    }
}
