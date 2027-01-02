// Under an answer about Lamplighter's own pages: a card with a row for each
// thing it named, then the buttons that open a page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The rows and the buttons.
struct OwnPagesView: View {
    let pages: OwnPagesRow
    let chat: OpenChat
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if !pages.rows.isEmpty {
                LinedCard {
                    ForEach(Array(pages.rows.enumerated()), id: \.offset) { _, link in
                        OwnPageRowView(link: link, press: press(link))
                    }
                }
            }
            // With none to show, the room for them goes too.
            if pages.buttons.contains(where: { press($0) != nil }) {
                FlowRow(spacing: Space.related) {
                    ForEach(Array(pages.buttons.enumerated()), id: \.offset) { _, link in
                        if let press = press(link) {
                            OwnPageButton(link: link, press: press)
                        }
                    }
                }
            }
        }
    }

    /// What the press does here. Nil when it can't be done, as where the page
    /// can't open.
    private func press(_ link: OwnPageLink) -> (() -> Void)? {
        switch link.press {
        case .open(let route)? where context.opens(route):
            return { context.navigation.open(route) }
        case .askToDelete(let named)?
        where context.canDelete(by: Calls.sessionDelete)
            && context.source.store.sessions[named] != nil:
            return { context.askToDelete(chat: named) }
        case .say(let words)? where chat.sends != nil:
            // When nothing was saved the button is there again, with the reason over
            // the box.
            return { Task { _ = await chat.say(words) } }
        default: return nil
        }
    }
}

/// One thing the answer named, with what is to say of it. A press opens it.
private struct OwnPageRowView: View {
    let link: OwnPageLink
    let press: (() -> Void)?

    var body: some View {
        if let press {
            Button(action: press) { words }.buttonStyle(.press(.row))
        } else {
            words
        }
    }

    private var words: some View {
        HStack(spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                OwnPageTitleView(title: link.title, role: .itemTitle)
                if let note = link.note {
                    MarkedTextView(inRow: note, role: .note, outsideLabel: ShellWords.fromOutside)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if press != nil { Chevron() }
        }
        .padding(.vertical, Space.blocks)
        .padding(.horizontal, Space.inCard)
        .contentShape(Rectangle())
    }
}

/// A button that opens a page, asks whether to delete a chat, or sends its own words.
private struct OwnPageButton: View {
    let link: OwnPageLink
    let press: () -> Void

    var body: some View {
        Button(action: press) {
            HStack(spacing: Space.inControl) {
                if deletes { Text(verbatim: OwnPageWords.delete.text) }
                switch link.title {
                case .sent(let title):
                    Text(MarkedTextView.rowLine(title, outsideLabel: ShellWords.fromOutside))
                        .lineLimit(1)
                case .words(let words): Text(verbatim: words.text)
                }
            }
        }
        .buttonStyle(.canvas(deletes ? .remove : .line, height: .small))
    }

    private var deletes: Bool {
        if case .askToDelete? = link.press { true } else { false }
    }
}

/// The name of a thing, or the app's words.
private struct OwnPageTitleView: View {
    let title: OwnPageTitle
    let role: TextRole

    var body: some View {
        switch title {
        case .sent(let name):
            MarkedTextView(inRow: name, role: role, outsideLabel: ShellWords.fromOutside)
        case .words(let words): Phrase(words, role)
        }
    }
}
