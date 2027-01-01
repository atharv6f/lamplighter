// The connections page: each app with the owner's accounts of it, the apps
// they have none of, then the web sites the browser can be signed in to, drawn only when the service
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
        } action: {
            Button {
                context.navigation.open(.addAccount(service: nil))
            } label: {
                Text(verbatim: AccountWords.add.text)
            }
            .buttonStyle(.canvas(.ink))
        } content: {
            VStack(alignment: .leading, spacing: Space.parts) {
                AccountsView(accounts: state.accounts, context: context)
                if let sites = state.sites {
                    SitesPart(sites: sites, context: context)
                }
                if context.opens(.sentAndChanged) {
                    TextLink(SentWords.title, icon: .sendOut) {
                        context.navigation.open(.sentAndChanged)
                    }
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

/// The apps with an account, a row for each, then the ones with none.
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
        case .apps(let rows, let notConnected):
            if rows.isEmpty, notConnected.isEmpty {
                Phrase(ConnectionsWords.noAccounts, .note)
            }
            if !rows.isEmpty {
                LinedCard {
                    ForEach(rows) { AppRowView(row: $0, context: context) }
                }
            }
            if !notConnected.isEmpty {
                LabelledPart(ConnectionsWords.notConnected) {
                    AppPills(apps: notConnected, context: context)
                }
            }
        }
    }
}

/// Apps to add an account of, by name.
struct AppPills: View {
    let apps: [AppHead]
    let context: ScreenContext

    var body: some View {
        FlowRow(spacing: Space.related) {
            ForEach(apps, id: \.service) { app in
                Button {
                    context.navigation.open(.addAccount(service: app.service))
                } label: {
                    RecordTextView(app.title, role: .said)
                }
                .buttonStyle(.pill)
            }
        }
    }
}

/// One app: its accounts, each a way to its page, and "Add" for one more.
private struct AppRowView: View {
    let row: AppRow
    let context: ScreenContext

    var body: some View {
        TileRow {
            AccountTile(row.app.icon)
        } title: {
            RecordTextView(row.app.title, role: .itemTitle)
        } detail: {
            VStack(alignment: .leading, spacing: Space.related) {
                FlowRow(spacing: Space.related) {
                    ForEach(row.accounts) { AccountChip(account: $0, context: context) }
                }
                ForEach(row.accounts.filter { $0.trouble != nil }) { AccountTrouble(account: $0) }
            }
        } trailing: {
            if row.canAdd {
                Button {
                    context.navigation.open(.addAccount(service: row.app.service))
                } label: {
                    Text(verbatim: AccountWords.addOne.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .accessibilityLabel(
                    Text(
                        MemoryLineText.drawn([
                            .words(AccountWords.addOne + " "), .record(row.app.title),
                        ])))
            }
        }
    }
}

/// One account, by its stamp, its name and whose it is.
private struct AccountChip: View {
    let account: ListedAccount
    let context: ScreenContext

    var body: some View {
        Button {
            context.navigation.open(.connector(server: account.id))
        } label: {
            HStack(spacing: Space.related) {
                AccountStampView(account.head.stamp, size: .chip)
                RecordTextView(account.head.short, role: .said).lineLimit(1)
                if let person = account.head.shortPerson {
                    RecordTextView(person, role: .itemDetail).lineLimit(1)
                }
            }
        }
        .buttonStyle(.fixedChip)
        .accessibilityLabel(Text(MemoryLineText.drawn([.record(account.head.whole)])))
        // Nothing where nobody is known: its name would be said twice.
        .accessibilityValue(Text(account.head.address.map { RecordTextView.drawn($0) } ?? ""))
    }
}

/// Why an account can't be used now: "Work: Its tools have changed".
private struct AccountTrouble: View {
    let account: ListedAccount

    var body: some View {
        if let trouble = account.trouble {
            HStack(spacing: Space.related) {
                Dot(.needs)
                MemoryLineText(
                    [.record(account.head.name), .words(": " + trouble)], role: .itemDetail)
            }
        }
    }
}

/// The round mark that tells one account from another.
struct AccountStampView: View {
    /// How big it is.
    enum Size: CGFloat {
        /// Beside a name in a row or a chip.
        case chip = 22
        /// Beside a page's title.
        case title = 44
    }

    let stamp: AccountStamp
    let size: Size

    init(_ stamp: AccountStamp, size: Size) {
        self.stamp = stamp
        self.size = size
    }

    var body: some View {
        Group {
            if let icon = stamp.symbol.flatMap(accountIcon) {
                IconView(icon, size: size == .title ? .size24 : .size12)
            } else {
                Text(RecordTextView.drawn(stamp.letter))
                    .textStyle(size == .title ? .heading : .small.semibold)
            }
        }
        .foregroundStyle(Palette.white)
        .frame(width: size.rawValue, height: size.rawValue)
        .background(Circle().fill(accountGround(stamp.colour)))
        // Its name is beside it.
        .accessibilityHidden(true)
    }
}
