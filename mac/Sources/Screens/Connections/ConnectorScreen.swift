// One account's page: how to sign in to it, what Lamplighter may do there,
// the account once it is connected, or what changed in its tools. Which of
// them shows is the account's own state, so the page moves on by itself.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// One account's page.
struct ConnectorScreen: View {
    let context: ScreenContext
    @State private var acts: ConnectorActs
    @State private var needsYou: NeedsYouPresses

    init(server: String, context: ScreenContext) {
        self.context = context
        _acts = State(
            initialValue: ConnectorActs(
                server: server, loader: context.source.loader, acts: context.acts,
                steps: context.steps, source: context.stepSource))
        _needsYou = State(initialValue: NeedsYouPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let listed = loader.state(Calls.connectorList, ConnectorListParams())
        page(connectorPageState(acts.server, listed: listed, got: acts.read, zone: context.zone))
            .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
            .background {
                // One that is gone has nothing to read.
                if isThere(listed) {
                    Color.clear.holdingRead(Calls.connectorGet, acts.params, in: loader)
                }
            }
            .environment(\.needsYouPresses, needsYou)
            .onDisappear {
                acts.closed()
                needsYou.leave()
            }
    }

    @ViewBuilder private func page(_ state: ConnectorPageState) -> some View {
        switch state {
        case .loading:
            AccountFrame(context: context) {
                EmptyView()
            } content: {
                Phrase(MemoryWords.loading, .note)
            }
        case .failed:
            AccountFrame(context: context) {
                EmptyView()
            } content: {
                MemoryReadFailed(tryAgain: readAgain)
            }
        case .notHere:
            AccountFrame(context: context) {
                EmptyView()
            } content: {
                Phrase(AccountWords.notHere, .note)
            }
        case .signIn(let head, let page):
            AccountSignInPage(head: head, page: page, acts: acts, context: context)
        case .choose(let page):
            AccountChoosePage(page: page, acts: acts, context: context)
        case .connected(let page):
            AccountConnectedPage(page: page, acts: acts, context: context)
                // The set-up goes on by itself, with the app's lamp lit.
                .onAppear {
                    guard context.navigation.isInSetUp else { return }
                    context.navigation.openTop(.setUp(.connectApps))
                }
        case .review(let page):
            AccountReviewPage(page: page, acts: acts, context: context)
        }
    }

    private func isThere(_ listed: ReadState<ConnectorListReturns>) -> Bool {
        guard case .loaded(let list) = listed else { return false }
        return list.connectors.contains { $0.server == acts.server }
    }

    private func readAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.connectorList, ConnectorListParams()) }
        Task { await loader.tryAgain(Calls.connectorGet, acts.params) }
    }
}

/// The frame of every page about an account: the way back, the title, and
/// perhaps what is done with the account as a whole at its right.
struct AccountFrame<Title: View, Action: View, Content: View>: View {
    let context: ScreenContext
    let title: Title
    let action: Action
    let content: Content

    init(
        context: ScreenContext, @ViewBuilder title: () -> Title,
        @ViewBuilder action: () -> Action = { EmptyView() },
        @ViewBuilder content: () -> Content
    ) {
        self.context = context
        self.title = title()
        self.action = action()
        self.content = content()
    }

    var body: some View {
        PlacePage {
            title
        } back: {
            // To the page it names, also when a new chat opened this one.
            if context.navigation.isInSetUp {
                BackLink(SetUpWords.back) { context.navigation.openTop(.setUp(.connectApps)) }
            } else {
                BackLink(ConnectionsWords.title) { context.navigation.openTop(.connections) }
            }
        } action: {
            action
        } content: {
            VStack(alignment: .leading, spacing: Space.cards) {
                AccountNeedsYou(context: context)
                content
            }
        }
    }
}

/// An account as the title of its page: its stamp and name, then its app and
/// whose it is.
struct AccountHeading<Mark: View>: View {
    let head: AccountHead
    let mark: Mark

    var body: some View {
        HStack(spacing: Space.inCard) {
            mark
            VStack(alignment: .leading, spacing: Space.inControl) {
                RecordTextView(head.name, role: .pageTitle)
                if let line = head.line { RecordTextView(line, role: .askWhy) }
            }
        }
    }
}

extension AccountHeading where Mark == AccountStampView {
    /// The title of a page where the mark can't be changed.
    init(head: AccountHead) {
        self.init(head: head, mark: AccountStampView(head.stamp, size: .title))
    }
}

extension EnvironmentValues {
    /// The icons of the companies' own apps on this Mac, or nil where the
    /// Mac may not be asked, as in a saved picture.
    @Entry var accountPictures: AccountPictures? = nil
}

/// An account's tile: its company's own picture where the app may show it,
/// and an icon and colours of ours where it may not.
struct AccountTile: View {
    let account: AccountIcon
    let size: TileSize
    @Environment(\.accountPictures) private var pictures
    @State private var appIcon: NSImage?

    init(_ account: AccountIcon, size: TileSize = .row) {
        self.account = account
        self.size = size
    }

    var body: some View {
        Group {
            if let appIcon {
                AppIconTile(appIcon, size: size)
            } else {
                drawn
            }
        }
        .onChange(of: account, initial: true) {
            appIcon = pictures?.picture(of: account).flatMap(NSImage.init(data:))
        }
    }

    @ViewBuilder private var drawn: some View {
        switch account {
        case .mail: Tile(.mail, .mail, size: size)
        case .calendar: Tile(.calendar, .calendar, size: size)
        case .page: Tile(.page, .page, size: size)
        case .messages: Tile(.messages, .messages, size: size)
        case .github: GitHubTile(size: size)
        case .other: Tile(.other, size: size)
        }
    }
}

/// Something the owner should know before the rest of the page: a dot, what
/// it is, a line under it, and perhaps a button.
struct AccountNotice<Line: View, Action: View>: View {
    let title: AppWords
    let line: Line
    let action: Action

    init(
        _ title: AppWords, @ViewBuilder line: () -> Line = { EmptyView() },
        @ViewBuilder action: () -> Action = { EmptyView() }
    ) {
        self.title = title
        self.line = line()
        self.action = action()
    }

    var body: some View {
        LinedCard {
            TileRow {
                Dot(.needs)
            } title: {
                Phrase(title, .itemTitle)
            } detail: {
                line
            } trailing: {
                action
            }
        }
    }
}

/// A quiet line under a card, after an icon.
struct AccountFoot: View {
    let icon: Icon?
    let words: AppWords

    init(_ words: AppWords, icon: Icon? = nil) {
        self.words = words
        self.icon = icon
    }

    var body: some View {
        Phrase(words, .itemDetail, icon: icon)
    }
}
