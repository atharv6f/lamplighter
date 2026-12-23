// The connections page: the owner's accounts and the ones they can add, then
// the web sites the browser can be signed in to, drawn only when the service
// offers them.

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
        let offersSites = context.memoryOffered.contains("sites")
        let state = connectionsState(
            ConnectionsReads(
                connectors: loader.state(Calls.connectorList, ConnectorListParams()),
                sites: offersSites ? loader.state(Calls.siteList, SiteListParams()) : nil),
            zone: context.zone)
        PlacePage(ConnectionsWords.title) {
            EmptyView()
        } content: {
            VStack(alignment: .leading, spacing: Space.parts) {
                AccountsView(accounts: state.accounts, context: context)
                if let sites = state.sites {
                    SitesPart(sites: sites, context: context)
                }
            }
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
        .background {
            if offersSites {
                Color.clear.holdingRead(Calls.siteList, SiteListParams(), in: loader)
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
