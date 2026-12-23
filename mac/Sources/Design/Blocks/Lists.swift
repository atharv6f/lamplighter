// The canvas's lists. A page outside the chat is a list of rows with a rule
// between each two, often under a small label. The settings group their rows
// in a soft card instead, each row with one control at its right.

import SwiftUI
import Words

/// Rows, one under another, with a rule between each two. The screen hands
/// in the rows; each is one view of the builder.
public struct RowList<Rows: View>: View {
    let rows: Rows

    /// The list of the rows handed in.
    public init(@ViewBuilder rows: () -> Rows) {
        self.rows = rows()
    }

    /// The rows, each with room above and below, and a rule above all but
    /// the first.
    public var body: some View {
        Group(subviews: rows) { rows in
            VStack(alignment: .leading, spacing: 0) {
                ForEach(rows) { row in
                    row
                        .padding(.vertical, Space.inCard)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .overlay(alignment: .top) {
                            if row.id != rows.first?.id {
                                Rectangle().fill(Palette.line).frame(height: 1)
                            }
                        }
                }
            }
        }
    }
}

/// A list under a small label, with perhaps a quiet word at the label's
/// right.
public struct RowGroup<Rows: View>: View {
    let label: AppWords
    let note: AppWords?
    let rows: Rows

    /// The group.
    public init(_ label: AppWords, note: AppWords? = nil, @ViewBuilder rows: () -> Rows) {
        self.label = label
        self.note = note
        self.rows = rows()
    }

    /// The label, then the list.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            HStack {
                Phrase(label, .label)
                Spacer()
                if let note { Phrase(note, .groupNote) }
            }
            RowList { rows }
        }
    }
}

/// A soft card of settings rows with a fine rule between each two. A row
/// stands over those below it, since the menu of a control in a row opens
/// downwards, and a press on the menu must reach it. The card orders its rows
/// itself: an order the rows were handed in with did not hold between one of
/// a list and the row after the list.
public struct SettingsCard<Rows: View>: View {
    let rows: Rows

    /// The card of the rows handed in.
    public init(@ViewBuilder rows: () -> Rows) {
        self.rows = rows()
    }

    /// The card.
    public var body: some View {
        Group(subviews: rows) { rows in
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(rows.enumerated()), id: \.element.id) { index, row in
                    row
                        .padding(.vertical, Space.inCard)
                        .padding(.horizontal, Space.inCard)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .overlay(alignment: .top) {
                            if index > 0 {
                                Rectangle().fill(Palette.line2).frame(height: 1)
                            }
                        }
                        .zIndex(Double(rows.count - index))
                }
            }
        }
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
    }
}

/// A settings card under a small label, with perhaps a note under it. A
/// card that stands alone on its page has no label.
public struct SettingsGroup<Rows: View>: View {
    let label: AppWords?
    let note: AppWords?
    let rows: Rows

    /// The group.
    public init(
        _ label: AppWords? = nil, note: AppWords? = nil, @ViewBuilder rows: () -> Rows
    ) {
        self.label = label
        self.note = note
        self.rows = rows()
    }

    /// The label, the card, then the note. The card is drawn over the
    /// note, so a menu a row opens stands over the note, and a press on the
    /// menu reaches it, not the note.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let label { Phrase(label, .label) }
            SettingsCard { rows }.zIndex(1)
            if let note { Phrase(note, .note) }
        }
    }
}

/// A settings row: a title, perhaps a line under it, and one control at its
/// right. The title and the line are views, so either can be a record's text.
public struct SettingsRow<Title: View, Detail: View, Control: View>: View {
    let title: Title
    let detail: Detail
    let control: Control

    /// The row.
    public init(
        @ViewBuilder title: () -> Title,
        @ViewBuilder detail: () -> Detail = { EmptyView() },
        @ViewBuilder control: () -> Control = { EmptyView() }
    ) {
        self.title = title()
        self.detail = detail()
        self.control = control()
    }

    /// The row.
    public var body: some View {
        HStack(spacing: Space.inCard) {
            SettingsRowWords(title: title, detail: detail)
            control
        }
    }
}

/// A settings row that opens another page: its words, perhaps a control,
/// and a chevron, the whole row pressable.
public struct SettingsLinkRow<Title: View, Detail: View, Control: View>: View {
    let title: Title
    let detail: Detail
    let control: Control
    let action: () -> Void

    /// The row, and what pressing it does.
    public init(
        @ViewBuilder title: () -> Title,
        @ViewBuilder detail: () -> Detail = { EmptyView() },
        @ViewBuilder control: () -> Control = { EmptyView() },
        action: @escaping () -> Void
    ) {
        self.title = title()
        self.detail = detail()
        self.control = control()
        self.action = action
    }

    /// The row, as a plain button.
    public var body: some View {
        Button(action: action) {
            HStack(spacing: Space.inCard) {
                SettingsRowWords(title: title, detail: detail)
                control
                Chevron()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}

/// A settings row's title and the line under it.
private struct SettingsRowWords<Title: View, Detail: View>: View {
    let title: Title
    let detail: Detail

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            title.role(.itemTitle)
            detail.role(.itemDetail)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
