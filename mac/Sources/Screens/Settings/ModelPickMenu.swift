// The list of models to pick from, opened under a use's button: a search box
// when it is long, the prices' headings when any model has one, then the
// models by account and those on this Mac.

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

/// What the list holds, in a menu of its own or in place of another menu's
/// entries.
struct ModelPickRows: View {
    let list: ModelPickList
    @Binding var typed: String
    /// The height its rows scroll past.
    var tallest = ModelPickRows.tallest
    let pick: (ModelPick) -> Void
    @FocusState private var searching: Bool

    var body: some View {
        if list.isLong {
            TextField(text: $typed, prompt: Text(verbatim: "")) {
                Text(verbatim: ModelPickWords.search.text)
            }
            .focused($searching)
            .takesTheKeyboard($searching)
            .accessibilityLabel(Text(verbatim: ModelPickWords.search.text))
            .fieldLook()
            .emptyWords(ModelPickWords.search, isEmpty: typed.isEmpty)
        }
        if list.hasPrices { headings }
        if list.groups.isEmpty {
            Phrase(ModelPickWords.nothingFound, .note).padding(Space.blocks)
        } else {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 0) {
                    ForEach(list.groups, id: \.self) { group in models(of: group) }
                }
                // The stack is an element of its own to VoiceOver; named, it
                // is the list that holds the models.
                .accessibilityElement(children: .contain)
                .accessibilityLabel(Text(verbatim: ModelPickWords.models.text))
            }
            .frame(height: min(rowsHeight, tallest))
        }
    }

    private var headings: some View {
        HStack(spacing: Space.blocks) {
            Phrase(ModelPickWords.prices, .itemDetail)
                .frame(maxWidth: .infinity, alignment: .leading)
            Phrase(ModelPickWords.input, .itemDetail).modifier(PriceColumn())
            Phrase(ModelPickWords.output, .itemDetail).modifier(PriceColumn())
            Color.clear.frame(width: Self.tick, height: 0)
        }
        .padding(.horizontal, Space.blocks)
        .padding(.top, Space.inControl)
    }

    @ViewBuilder private func models(of group: ModelPickGroup) -> some View {
        if let title = group.title {
            AccountTitleView(title, role: .label)
                .padding(.horizontal, Space.blocks)
                .frame(height: Self.titleHeight, alignment: .bottomLeading)
        }
        ForEach(group.rows, id: \.pick) { model in
            Button {
                pick(model.pick)
            } label: {
                row(model)
            }
            .buttonStyle(.press(.row))
            .accessibilityAddTraits(model.isChosen ? .isSelected : [])
            .menuChoice { pick(model.pick) }
        }
    }

    private func row(_ model: ModelPickRow) -> some View {
        HStack(spacing: Space.blocks) {
            VStack(alignment: .leading, spacing: 0) {
                if let name = model.name {
                    RecordTextView(name, role: .pairValue)
                } else {
                    Phrase(ModelPickWords.none, .pairValue)
                }
                if let weak = model.weak { Phrase(weak, .itemDetail) }
            }
            .lineLimit(1)
            .frame(maxWidth: .infinity, alignment: .leading)
            if let input = model.input {
                Phrase(input, .itemDetail).modifier(PriceColumn())
            }
            if let output = model.output {
                Phrase(output, .itemDetail).modifier(PriceColumn())
            }
            if let away = model.away { Phrase(away, .itemDetail) }
            // Every row keeps the tick's place, so the prices stand in line.
            IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                .opacity(model.isChosen ? 1 : 0)
                .frame(width: Self.tick)
        }
        .padding(.horizontal, Space.blocks)
        .frame(height: Self.height(of: model))
        .contentShape(RoundedRectangle(cornerRadius: Radius.small))
    }

    /// The height of every row and title, so a short list is no taller than
    /// what it holds. A scroll view has no height of its own.
    private var rowsHeight: CGFloat {
        list.groups.reduce(0) { height, group in
            height + (group.title == nil ? 0 : Self.titleHeight)
                + group.rows.reduce(0) { $0 + Self.height(of: $1) }
        }
    }

    /// A row's height, with room for what is said of a weak model.
    private static func height(of model: ModelPickRow) -> CGFloat { model.weak == nil ? 32 : 48 }

    private static let titleHeight: CGFloat = 32
    static let tallest: CGFloat = 416
    private static let tick: CGFloat = 14
}

/// A price's place, the same in the headings and in every row.
private struct PriceColumn: ViewModifier {
    func body(content: Content) -> some View {
        content.lineLimit(1).fixedSize().frame(width: 52, alignment: .trailing)
    }
}
