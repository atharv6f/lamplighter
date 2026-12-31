// The page that adds an account: the apps to pick from, then how to sign in
// to the one picked. Once the owner has signed in, the account's own page
// takes this one's place and asks what Lamplighter may do there.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page that adds an account.
struct AddAccountScreen: View {
    let service: String?
    let context: ScreenContext
    @State private var acts: AddAccountActs

    init(service: String?, context: ScreenContext) {
        self.service = service
        self.context = context
        _acts = State(
            initialValue: AddAccountActs(
                acts: context.acts, steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        let loader = context.source.loader
        AccountFrame(context: context) {
            PageTitle(AccountWords.add)
        } content: {
            content(
                addAccountState(
                    service, listed: loader.state(Calls.connectorList, ConnectorListParams())))
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
        // The service may take the sign-in only at a later "Try again".
        .onChange(of: acts.signIn.wasTaken) { goOn() }
        .onDisappear { acts.closed() }
    }

    @ViewBuilder private func content(_ state: AddAccountState) -> some View {
        switch state {
        case .loading: Phrase(MemoryWords.loading, .note)
        case .failed:
            MemoryReadFailed {
                Task {
                    await context.source.loader.tryAgain(
                        Calls.connectorList, ConnectorListParams())
                }
            }
        case .notOffered: Phrase(AccountWords.notOffered, .note)
        case .pick(let apps): AppPills(apps: apps, context: context)
        case .signIn(let app, let ways): signIn(app, ways)
        }
    }

    @ViewBuilder private func signIn(_ app: AppHead, _ ways: [NewAccountWay]) -> some View {
        HStack(spacing: Space.inCard) {
            AccountTile(app.icon)
            RecordTextView(app.title, role: .partTitle)
        }
        NewAccountForm(app: app, ways: ways, acts: acts, context: context)
        NewAccountCancel(acts: acts) { context.navigation.back() }
    }

    /// Opens the account's own page in place of this one, unless the owner has
    /// gone elsewhere meanwhile.
    private func goOn() {
        guard acts.signIn.wasTaken, let server = acts.server,
            context.navigation.current == .addAccount(service: service)
        else { return }
        context.navigation.openInstead(.connector(server: server))
    }
}

/// How to sign in to a new account: whose it is where there is a key already,
/// and what to do. On the page that adds one, and in the card of what
/// asked for the app.
struct NewAccountForm: View {
    let app: AppHead
    let ways: [NewAccountWay]
    let acts: AddAccountActs
    let context: ScreenContext
    /// The way to sign in the owner picked, by its name.
    @State private var picked: String?

    var body: some View {
        if ways.count > 1 { whose }
        if let way = ways.first(where: { $0.id == picked }) ?? ways.first {
            AccountSignInForm(
                page: way.page, signIn: acts.signIn,
                maySend: context.memoryMaySend(Calls.connectorAdd).sends, context: context
            ) {
                await acts.connect(app, way, typed: $0, listed: context.listedAccountIds)
            }
            // What was typed for one way is not carried to another.
            .id(way.id)
        }
        MemoryAfter(control: acts.add, zone: context.zone)
    }

    /// Whose account it is, since a key works only for the one who made it.
    private var whose: some View {
        LabelledPart(AccountWords.whose) {
            LinedCard {
                ForEach(ways) { way in
                    let isPicked = way.id == (picked ?? ways.first?.id)
                    Button {
                        picked = way.id
                    } label: {
                        HStack(spacing: Space.inCard) {
                            if let person = way.person {
                                RecordTextView(person, role: .itemTitle)
                            } else {
                                Phrase(AccountWords.someoneElses, .itemTitle)
                            }
                            Spacer(minLength: 0)
                            if isPicked { IconView(.check, size: .size16) }
                        }
                        .padding(Space.inCard)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.press(.row))
                    .accessibilityAddTraits(isPicked ? .isSelected : [])
                }
            }
        }
        .disabled(acts.signIn.standing == .waiting)
    }
}

/// "Cancel" under a new account's sign-in, which gives up one that waits in the
/// browser.
struct NewAccountCancel: View {
    let acts: AddAccountActs
    let cancel: () -> Void

    var body: some View {
        TextLink(AccountWords.cancel) {
            Task { await acts.cancelled() }
            cancel()
        }
    }
}
