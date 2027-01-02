// The list of models to pick from, opened under a use's button or in the menu
// beside the send button: a search box when it is long, then the models.

import Core
import Design
import SwiftUI
import Words

/// The open list of models.
struct ModelPickMenu: View {
    let list: ModelPickList
    @Bindable var presses: SetModelsPresses
    var tallest = ModelPickRows.tallest
    let pick: (ModelPick) -> Void

    var body: some View {
        PageMenu(width: .wide, close: { presses.closeList() }) {
            ModelPickRows(list: list, typed: $presses.typed, tallest: tallest, pick: pick)
        }
    }
}

/// What the list holds, in a menu of its own or over another menu's entries.
struct ModelPickRows: View {
    let list: ModelPickList
    @Binding var typed: String
    /// The height its rows scroll past.
    var tallest = ModelPickRows.tallest
    let pick: (ModelPick) -> Void
    @FocusState private var searching: Bool
    @Environment(\.textScale) private var scale
    /// The row the keys moved to, by its place in the list.
    @State private var moved: Int?

    var body: some View {
        if list.isLong {
            TextField(text: $typed, prompt: Text(verbatim: "")) {
                Text(verbatim: ModelPickWords.search.text)
            }
            .focused($searching)
            .takesTheKeyboard($searching)
            .accessibilityLabel(Text(verbatim: ModelPickWords.search.text))
            .movesThroughItsList(
                move: { moved = highlightMoved(highlighted, by: $0, among: rows.count) },
                pick: highlighted.map { row in { pick(rows[row].pick) } }
            )
            .onChange(of: typed) { moved = nil }
            .fieldLook()
            .emptyWords(ModelPickWords.search, isEmpty: typed.isEmpty)
        }
        if list.groups.isEmpty {
            Phrase(ModelPickWords.nothingFound, .note).padding(Space.blocks)
        } else {
            ScrollViewReader { scroll in
                ScrollView {
                    Group {
                        if list.isLong {
                            LazyVStack(alignment: .leading, spacing: 0) { groups }
                        } else {
                            // All of it is made at once: the menu counts these
                            // rows among its entries, for the arrow keys.
                            VStack(alignment: .leading, spacing: 0) { groups }
                        }
                    }
                    // The stack is an element of its own to VoiceOver; named, it
                    // is the list that holds the models.
                    .accessibilityElement(children: .contain)
                    .accessibilityLabel(Text(verbatim: ModelPickWords.models.text))
                }
                .frame(height: min(rowsHeight, tallest))
                .onAppear { scroll.scrollTo(toBeSeen) }
                // The search is empty again before a model found with it is the
                // one in use, so that change is followed too.
                .onChange(of: toBeSeen) { scroll.scrollTo(toBeSeen) }
                .onChange(of: typed) { scroll.scrollTo(toBeSeen) }
            }
        }
    }

    private var rows: [ModelPickRow] { list.groups.flatMap(\.rows) }

    /// The row that Return picks: the one the keys moved to, or the first that
    /// fits what is typed.
    private var highlighted: Int? {
        let first = typed.contains { !$0.isWhitespace } ? 0 : nil
        return (moved ?? first).flatMap { $0 < rows.count ? $0 : nil }
    }

    /// The row to scroll to: the highlighted one, or the model in use, which may
    /// be far down among an account's.
    private var toBeSeen: ModelPick? {
        highlighted.map { rows[$0].pick } ?? rows.first(where: \.isChosen)?.pick
    }

    private var groups: some View {
        // A group is told by its first model, so a pick in it does not make it a
        // new one, which would scroll away.
        ForEach(list.groups, id: \.rows.first?.pick) { group in models(of: group) }
    }

    @ViewBuilder private func models(of group: ModelPickGroup) -> some View {
        if let title = group.title {
            AccountTitleView(title, role: .label)
                .padding(.horizontal, Space.blocks)
                .frame(height: Self.height(atScale: scale), alignment: .bottomLeading)
        }
        ForEach(group.rows, id: \.pick) { model in
            if list.isLong {
                // Its keys are the search field's: only the rows in sight are
                // drawn, so the menu can't count them.
                button(model)
            } else {
                button(model).menuChoice { pick(model.pick) }
            }
        }
    }

    private func button(_ model: ModelPickRow) -> some View {
        Button {
            pick(model.pick)
        } label: {
            row(model)
        }
        .buttonStyle(.press(.row))
        .background(
            RoundedRectangle(cornerRadius: Radius.small)
                .fill(isHighlighted(model) ? Palette.fill : .clear)
        )
        .accessibilityAddTraits(model.isChosen ? .isSelected : [])
        .id(ModelPick?.some(model.pick))
    }

    private func isHighlighted(_ model: ModelPickRow) -> Bool {
        highlighted.map { rows[$0].pick == model.pick } ?? false
    }

    private func row(_ model: ModelPickRow) -> some View {
        HStack(spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: 0) {
                if let name = model.name {
                    RecordTextView(name, role: .pairValue)
                } else {
                    Phrase(ModelPickWords.none, .pairValue)
                }
                if let place = model.place { AccountTitleView(place, role: .itemDetail) }
                if let weak = model.weak { Phrase(weak, .itemDetail) }
            }
            .lineLimit(1)
            .frame(maxWidth: .infinity, alignment: .leading)
            if let away = model.away { Phrase(away, .itemDetail) }
            // Every row keeps the tick's place, so what stands left of it is in line.
            IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                .opacity(model.isChosen ? 1 : 0)
                .frame(width: Self.tick)
        }
        .padding(.horizontal, Space.blocks)
        .frame(height: Self.height(of: model, atScale: scale))
        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
    }

    /// The height of every row and title, so a short list is no taller than
    /// what it holds. A scroll view has no height of its own.
    private var rowsHeight: CGFloat {
        list.groups.reduce(0) { height, group in
            height + (group.title == nil ? 0 : Self.height(atScale: scale))
                + group.rows.reduce(0) { $0 + Self.height(of: $1, atScale: scale) }
        }
    }

    /// A row's height, with room for what is said under the name. The room
    /// grows with the text, or the rows would run into each other.
    static func height(of model: ModelPickRow, atScale scale: CGFloat) -> CGFloat {
        let detail = TextRole.itemDetail.lineHeight * scale
        return height(atScale: scale)
            + (model.place == nil ? 0 : detail) + (model.weak == nil ? 0 : detail)
    }

    /// The height of a group's title, and of a row with a name alone.
    private static func height(atScale scale: CGFloat) -> CGFloat {
        TextRole.pairValue.lineHeight * scale + 14
    }

    static let tallest: CGFloat = 416
    private static let tick: CGFloat = 14
}
