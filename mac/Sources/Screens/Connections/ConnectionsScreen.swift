// The connections page: each connector with its line and its control, then
// the rows under "Also within reach" for web sites, repositories and
// working copies, each drawn only when the service offers it.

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
        } lead: {
            Phrase(ConnectionsWords.lead, .lead)
        } content: {
            ConnectorListView(list: state.connectors, context: context)
            if !state.reach.isEmpty {
                SettingsGroup(ConnectionsWords.withinReach) {
                    ForEach(state.reach) { row in
                        SettingsLinkRow {
                            Phrase(row.title, .itemTitle)
                        } detail: {
                            Phrase(row.line, .itemDetail)
                        } action: {
                            context.navigation.open(row.route)
                        }
                    }
                }
            }
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
        .modifier(ReachReads(offered: offered, loader: loader))
    }
}

/// Holds the reads of the rows under "Also within reach" that the service
/// offers.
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

/// The connectors, the ones waiting for the owner first.
private struct ConnectorListView: View {
    let list: ConnectionsList
    let context: ScreenContext

    var body: some View {
        switch list {
        case .loading:
            Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed {
                Task {
                    await context.source.loader.tryAgain(
                        Calls.connectorList, ConnectorListParams())
                }
            }
        case .rows(let rows) where rows.isEmpty:
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(ConnectionsWords.noConnectors, .note)
                Phrase(
                    ConnectionsWords.addingAConnector(connectorsFolder(of: context.source.role)),
                    .note)
            }
        case .rows(let rows):
            RowList {
                ForEach(rows) { row in
                    ConnectorRowView(row: row, navigation: context.navigation)
                }
            }
        }
    }
}

/// One connector's row: its name and line, with "Review", "Connect" or a
/// chevron at its right. Each opens the connector's page, where the review
/// or the sign-in is.
private struct ConnectorRowView: View {
    let row: ConnectorRow
    let navigation: Navigation

    var body: some View {
        let open = { navigation.open(.connector(server: row.server)) }
        ListRow {
            RecordTextView(row.name, role: .itemTitle)
        } detail: {
            Phrase(row.line, .itemDetail)
        } mark: {
            if row.waits { Dot(.needs) }
        } trailing: {
            switch row.control {
            case .review:
                Button(action: open) { Text(verbatim: ConnectionsWords.review.text) }
                    .buttonStyle(.canvas(.ink, height: .small))
            case .connect:
                Button(action: open) { Text(verbatim: ConnectionsWords.connect.text) }
                    .buttonStyle(.canvas(.line, height: .small))
            case .open:
                Chevron()
            }
        }
        .contentShape(Rectangle())
        .onTapGesture(perform: open)
        .accessibilityAddTraits(.isButton)
    }
}
