// "2 links" at a chat's head, which opens what the chat uses and the chats it
// is used in ("Links"), and the same said before the chat is deleted.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The button and its menu. It is drawn once there is a link, and holds the
/// read of them for the whole page.
struct ChatLinksButton: View {
    let session: SessionId
    let context: ScreenContext
    @State private var isOpen: Bool

    /// A picture's fixture may hold the menu open.
    init(session: SessionId, context: ScreenContext) {
        self.session = session
        self.context = context
        _isOpen = State(initialValue: context.local["chat.links_open"] == .bool(true))
    }

    var body: some View {
        // A stack holds the read, since a button that isn't there is no view.
        HStack(spacing: 0) {
            if let menu = chatLinksMenu(context.links(of: session), of: session) {
                CountButton(
                    icon: .link, words: LinksWords.count(menu.count), isOpen: $isOpen,
                    opensToward: .topTrailing
                ) {
                    ChatLinksMenuView(menu: menu, session: session, context: context) {
                        isOpen = false
                    }
                }
            }
        }
        .holdingLinks(of: session, in: context.source.loader)
    }
}

/// "2 links" or "3 artifacts", and the menu it opens under itself.
struct CountButton<Menu: View>: View {
    let icon: Icon
    let words: AppWords
    @Binding var isOpen: Bool
    /// The corner of the button that the menu lines up with.
    let opensToward: Alignment
    @ViewBuilder let menu: () -> Menu

    var body: some View {
        Button {
            isOpen.toggle()
        } label: {
            HStack(spacing: Space.related) {
                IconView(icon, size: .size14)
                Text(verbatim: words.text).textStyle(.body)
            }
            .foregroundStyle(Palette.ink3)
            .padding(.vertical, Space.inControl)
            .padding(.horizontal, Space.related)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.mark(radius: Radius.small)))
        .overlay(alignment: opensToward) {
            if isOpen { menu().offset(y: 34).fixedSize() }
        }
    }
}

/// The menu: what the chat uses, where it is used, and a new chat with it.
private struct ChatLinksMenuView: View {
    let menu: ChatLinksMenu
    let session: SessionId
    let context: ScreenContext
    let close: () -> Void

    /// How tall the names stand before they scroll.
    private let tallest: CGFloat = 360

    var body: some View {
        PageMenu(close: close) {
            ScrollView {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    part(LinksWords.uses, menu.uses)
                    part(LinksWords.usedIn, menu.usedIn)
                }
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(maxHeight: tallest)
            .fixedSize(horizontal: false, vertical: true)
            if context.acts != nil {
                MenuRule()
                MenuEntry(LinksWords.useInNewChat) {
                    close()
                    context.use(inNewChat: session)
                }
            }
        }
    }

    @ViewBuilder private func part(_ heading: AppWords, _ entries: [LinkedEntry]) -> some View {
        if !entries.isEmpty {
            MenuHeading(heading)
            ForEach(Array(entries.enumerated()), id: \.offset) { _, entry in
                MenuEntry(label: Text(RecordTextView.drawn(entry.title))) {
                    close()
                    context.navigation.open(entry.page)
                }
                .lineLimit(1)
                .disabled(!context.opens(entry.page))
            }
        }
    }
}

/// Before a chat is deleted: the chats that used it.
struct ChatUsedInLine: View {
    let session: SessionId
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let line = usedInBeforeDeleting(context.links(of: session)) {
                JobsLineView(line, role: .askWhy)
            }
        }
        .holdingLinks(of: session, in: context.source.loader)
    }
}

extension View {
    /// Holds what the chat links and which chats link it.
    fileprivate func holdingLinks(of session: SessionId, in loader: ReadLoader) -> some View {
        holdingRead(Calls.linkList, LinkListParams(session: session), in: loader)
    }
}
