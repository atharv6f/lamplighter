// The card under a number that was pressed on a page: the rows it is made
// from, as their sheet shows them, and the way to that sheet.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The card under a pressed number, while one is open.
struct NumberCardView: View {
    let numbers: PageNumbers
    let session: SessionId
    let context: ScreenContext
    @State private var size = CGSize.zero

    private static let width: CGFloat = 340
    private static let tallest: CGFloat = 220

    var body: some View {
        GeometryReader { room in
            if let card = numbers.card {
                VStack(alignment: .leading, spacing: Space.related) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                        RecordTextView(card.title, role: .numberTitle)
                        Spacer(minLength: 0)
                        TextLink(CommentWords.close) { numbers.close() }
                    }
                    rows(of: card)
                }
                .commentCard()
                .frame(width: min(Self.width, room.size.width))
                .onGeometryChange(for: CGSize.self, of: \.size) { size = $0 }
                .offset(
                    x: place(card.left, size.width, in: room.size.width),
                    y: place(card.bottom + Space.related, size.height, in: room.size.height)
                )
                .accessibilityElement(children: .contain)
            }
        }
        .padding(Space.inCard)
    }

    /// Under the number, and never over the page's edge.
    private func place(_ wanted: Double, _ length: CGFloat, in room: CGFloat) -> CGFloat {
        min(max(wanted - Space.inCard, 0), max(room - length, 0))
    }

    @ViewBuilder private func rows(of card: NumberCard) -> some View {
        switch card.rows {
        case .reading: EmptyView()
        case .couldNotRead: Phrase(MadePageWords.couldNotReadBehind, .chatDetailText)
        case .read(let found):
            if found.rows.isEmpty {
                Phrase(MadePageWords.noRowsBehind, .chatDetailText)
            } else {
                table(found)
                if found.count > found.rows.count {
                    Phrase(MadePageWords.firstOf(found.rows.count, found.count), .chatDetailText)
                }
            }
            let sheet = Route.artifact(session, found.sheet)
            Button {
                context.navigation.open(sheet)
            } label: {
                HStack(spacing: Space.related) {
                    IconView(.sheet, size: .size16).foregroundStyle(Palette.ink3)
                    RecordTextView(RecordText(found.title), role: .numberCell).lineLimit(1)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .disabled(!context.opens(sheet))
        }
    }

    private func table(_ found: PageBehindReturns) -> some View {
        ScrollView([.horizontal, .vertical]) {
            Grid(
                alignment: .leading, horizontalSpacing: Space.cards, verticalSpacing: Space.related
            ) {
                GridRow {
                    ForEach(Array(found.columns.enumerated()), id: \.offset) { _, name in
                        RecordTextView(RecordText(name), role: .numberColumn)
                    }
                }
                ForEach(found.rows, id: \.part) { row in
                    GridRow {
                        ForEach(Array(row.cells.enumerated()), id: \.offset) { _, cell in
                            RecordTextView(RecordText(cell), role: .numberCell)
                        }
                    }
                }
            }
            // A long text in a cell stays on its line and is scrolled to.
            .fixedSize()
        }
        .scrollBounceBehavior(.basedOnSize)
        .frame(maxHeight: Self.tallest)
        .fixedSize(horizontal: false, vertical: true)
    }
}

extension TextRole {
    /// The number that was pressed.
    fileprivate static let numberTitle = TextRole(.body.semibold, Palette.ink)
    /// The name of a column of its rows.
    fileprivate static let numberColumn = TextRole(.small, Palette.ink3)
    /// A cell of one, and the name of their sheet.
    fileprivate static let numberCell = TextRole(.body, Palette.ink)
}
