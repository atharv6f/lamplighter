// The views of things linked in a chat: the view of each of the area's part
// lines, and what the chat's own page asks of it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The view lines of what is linked in a chat.
enum LinksViews {
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = [
        PartViewLine(line: LinksRoutes.pickList) { AnyView(LinksPickList(context: $0)) },
        PartViewLine(line: LinksRoutes.homePickList) { AnyView(LinksHomePickList(context: $0)) },
        PartViewLine(line: LinksRoutes.menuEntries) { AnyView(LinksMenuEntries(context: $0)) },
    ]
}

@MainActor extension ScreenContext {
    /// Whether the service finds things to link and takes them in a message.
    var takesLinks: Bool {
        source.store.facts?.offers(LinksRoutes.capability) == true
    }

    /// What the chat links and which chats link it, once the service said.
    func links(of session: SessionId) -> LinkListReturns? {
        guard
            case .loaded(let links) = source.loader.state(
                Calls.linkList, LinkListParams(session: session))
        else { return nil }
        return links
    }

    /// Starts a new chat with this one linked in its first message.
    func use(inNewChat session: SessionId) {
        Task {
            // The service gives its name, and whether it is kept on this Mac.
            let link = thingLink(.chat, session.rawValue)
            guard let choice = await source.loader.linkChoice(for: link) else { return }
            navigation.openHome(linking: choice)
        }
    }

    /// Starts a new chat with this artifact linked in its first message, and
    /// these words about it in the message box.
    func use(inNewChat artifact: ArtifactId, writing draft: AppWords? = nil) {
        Task {
            let link = thingLink(.artifact, artifact.rawValue)
            guard let choice = await source.loader.linkChoice(for: link) else { return }
            if let draft {
                navigation.openHome(linking: choice, writing: draft)
            } else {
                navigation.openHome(linking: choice)
            }
        }
    }
}

extension View {
    /// Lets things be linked in the composer inside: a pasted link becomes a
    /// chip, and an "@" typed anywhere in the draft opens the list. With no
    /// `picking` it does neither.
    func linksThings(in picking: (any LinkPicking)?, asking loader: ReadLoader) -> some View {
        environment(\.composerCursor, picking.map(composerCursor))
            .environment(
                \.composerTextPaste,
                picking.map { picking in
                    ComposerTextPaste { text in
                        guard let link = copiedLink(text) else { return false }
                        Task {
                            // One that leads nowhere is a text like any other.
                            if await !picking.link(copied: link, asking: loader) {
                                picking.write(link)
                            }
                        }
                        return true
                    }
                })
    }
}

/// Where the cursor is in a draft things can be linked in, with the "@" and
/// what is typed after it marked while the list is open.
@MainActor private func composerCursor(in picking: any LinkPicking) -> ComposerCursor {
    let links = picking.links
    return ComposerCursor(
        after: links.afterCursor, marked: picking.typedAfterAt.map { $0.count + 1 } ?? 0,
        typed: links.typed, moved: links.moved)
}

/// In a chat's own menu: starts a new chat with this one linked in it, or
/// copies its link to paste in another.
private struct LinksMenuEntries: View {
    let context: ScreenContext
    @Environment(\.chatPart) private var part

    var body: some View {
        // The menu's folders stand in place of its entries.
        let window = ChatsInOrderWindow.of(context.navigation, local: context.local)
        if let part, !window.movingChat {
            if context.acts != nil {
                MenuEntry(LinksWords.useInNewChat) {
                    part.closeMenu()
                    context.use(inNewChat: part.session)
                }
            }
            MenuEntry(LinksWords.copyLink) {
                part.closeMenu()
                copyForThisMacOnly(
                    thingLink(.chat, part.session.rawValue), to: NSPasteboard.general)
            }
        }
    }
}
