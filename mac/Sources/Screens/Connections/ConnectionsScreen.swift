// The connections page: the owner's accounts and the ones they can add, each
// with its tile and its control, then the rows for web sites, repositories
// and working copies, each drawn only when the service offers it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The connections page.
struct ConnectionsScreen: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let offered = context.memoryOffered
        let state = connectionsState(
            ConnectionsReads(
                connectors: loader.state(Calls.connectorList, ConnectorListParams()),
                sites: offered.contains("sites")
                    ? loader.state(Calls.siteList, SiteListParams()) : nil,
                repos: offered.contains("coding")
                    ? loader.state(Calls.repoList, RepoListParams()) : nil,
                copies: offered.contains("coding")
                    ? loader.state(Calls.copyList, CopyListParams()) : nil),
            zone: context.zone)
        PlacePage(ConnectionsWords.title) {
            EmptyView()
        } content: {
            VStack(alignment: .leading, spacing: Space.parts) {
                AccountsView(accounts: state.accounts, context: context)
                if !state.reach.isEmpty {
                    LabelledPart(ConnectionsWords.withinReach) {
                        LinedCard {
                            ForEach(state.reach) { row in
                                ReachRowView(row: row) { context.navigation.open(row.route) }
                            }
                        }
                    }
                }
            }
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
        .modifier(ReachReads(offered: offered, loader: loader))
    }
}

/// Holds the reads of the rows for web sites, repositories and working
/// copies that the service offers.
private struct ReachReads: ViewModifier {
    let offered: Set<String>
    let loader: ReadLoader

    func body(content: Content) -> some View {
        content
            .background {
                if offered.contains("sites") {
                    Color.clear.holdingRead(Calls.siteList, SiteListParams(), in: loader)
                }
            }
            .background {
                if offered.contains("coding") {
                    Color.clear
                        .holdingRead(Calls.repoList, RepoListParams(), in: loader)
                        .holdingRead(Calls.copyList, CopyListParams(), in: loader)
                }
            }
    }
}

/// The owner's accounts, then the ones they can add.
private struct AccountsView: View {
    let accounts: AccountsList
    let context: ScreenContext

    var body: some View {
        switch accounts {
        case .loading:
            Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed {
                Task {
                    await context.source.loader.tryAgain(
                        Calls.connectorList, ConnectorListParams())
                }
            }
        case .accounts(let yours, let add):
            if yours.isEmpty, add.isEmpty {
                Phrase(ConnectionsWords.noAccounts, .note)
            }
            if !yours.isEmpty { list(ConnectionsWords.yourAccounts, yours) }
            if !add.isEmpty { list(ConnectionsWords.addAccount, add) }
        }
    }

    private func list(_ label: AppWords, _ rows: [AccountRow]) -> some View {
        LabelledPart(label) {
            LinedCard {
                ForEach(rows) { row in
                    AccountRowView(row: row) {
                        context.navigation.open(.connector(server: row.head.server))
                    }
                }
            }
        }
    }
}

/// One account's row. One that waits for the owner, or that they can add,
/// has a button; any other opens wherever it is pressed.
private struct AccountRowView: View {
    let row: AccountRow
    let open: () -> Void

    var body: some View {
        if let words = row.control.button {
            buttoned(words)
        } else {
            Button(action: open) {
                content {
                    Chevron()
                }
            }
            .buttonStyle(.press(.row))
        }
    }

    private func buttoned(_ words: AppWords) -> some View {
        content {
            Button(action: open) { Text(verbatim: words.text) }
                .buttonStyle(.canvas(row.waits ? .ink : .line, height: .small))
        }
    }

    private func content<Trailing: View>(@ViewBuilder trailing: () -> Trailing) -> some View {
        TileRow {
            AccountTile(row.head.icon)
        } title: {
            RecordTextView(row.head.title, role: .itemTitle)
        } detail: {
            if let line = row.line {
                HStack(spacing: Space.related) {
                    Dot(.needs)
                    Phrase(line, .itemDetail)
                }
            }
        } trailing: {
            trailing()
        }
    }
}

/// The row of web sites, repositories or working copies.
private struct ReachRowView: View {
    let row: ReachRow
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            TileRow {
                Tile(icon)
            } title: {
                Phrase(row.title, .itemTitle)
            } trailing: {
                if let count = row.count { Phrase(count, .said) }
                Chevron()
            }
        }
        .buttonStyle(.press(.row))
    }

    private var icon: Icon {
        switch row.route {
        case .repos: .code
        case .copies: .copy
        default: .web
        }
    }
}
