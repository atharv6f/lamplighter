// Connecting an app in the card of what asked for it: over a chat's message
// box, and on a job's page. The sign-in and the answers are those of the pages
// under Connections.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The steps of connecting an app, from its sign-in to what it may do there.
struct ConnectHereView: View {
    let app: AppNeeded
    /// The job that asked, or nil for a chat.
    let job: JobId?
    let context: ScreenContext
    /// Closes the steps. An account that was made stays, and is gone on with.
    let cancel: () -> Void
    @State private var adding: AddAccountActs

    init(app: AppNeeded, job: JobId?, context: ScreenContext, cancel: @escaping () -> Void) {
        self.app = app
        self.job = job
        self.context = context
        self.cancel = cancel
        _adding = State(
            initialValue: AddAccountActs(
                acts: context.acts, steps: context.steps, source: context.stepSource))
    }

    var body: some View {
        let loader = context.source.loader
        let listed = loader.state(Calls.connectorList, ConnectorListParams())
        let server = accountToFinish(of: app.service, made: adding.server, listed: listed)
        VStack(alignment: .leading, spacing: Space.inCard) {
            content(
                connectHereStep(
                    app.service, made: adding.server, listed: listed,
                    got: server.map {
                        loader.state(Calls.connectorGet, ConnectorGetParams(server: $0))
                    } ?? .notAsked,
                    zone: context.zone))
        }
        .background {
            if let server {
                Color.clear
                    .holdingRead(
                        Calls.connectorGet, ConnectorGetParams(server: server), in: loader
                    )
                    .id(server)
            }
        }
        .onDisappear { adding.closed() }
    }

    @ViewBuilder private func content(_ step: ConnectHereStep) -> some View {
        switch step {
        case .loading: Phrase(MemoryWords.loading, .note)
        case .failed: MemoryReadFailed(tryAgain: readAgain)
        case .notOffered: Phrase(AccountWords.notOffered, .note)
        case .signIn(let head, let ways):
            VStack(alignment: .leading, spacing: Space.inCard) {
                TallBox { _, _ in
                } content: {
                    VStack(alignment: .leading, spacing: Space.inCard) {
                        NewAccountForm(app: head, ways: ways, acts: adding, context: context)
                    }
                }
                NewAccountCancel(acts: adding, cancel: cancel)
            }
            // Each step by itself, since a later one can be the taller.
            .comesClearOfTheFoot()
        case .choose(let page):
            ConnectHereChoose(page: page, job: job, context: context, cancel: cancel)
                .comesClearOfTheFoot()
                .id(page.head.server)
        case .look(let server):
            Button {
                context.navigation.open(.connector(server: server))
            } label: {
                Text(verbatim: ConnectHereWords.lookAtIt.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
        case .connected:
            // Until the service has sent the work on and the card goes.
            MemoryLineText(ConnectHereWords.connected(app), role: .note)
        }
    }

    private func readAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.connectorList, ConnectorListParams()) }
        guard let server = adding.server else { return }
        Task {
            await loader.tryAgain(Calls.connectorGet, ConnectorGetParams(server: server))
        }
    }
}

/// What Lamplighter may do in the account just signed in to.
private struct ConnectHereChoose: View {
    let page: ChoosePage
    let context: ScreenContext
    let cancel: () -> Void
    @State private var acts: ConnectorActs

    init(page: ChoosePage, job: JobId?, context: ScreenContext, cancel: @escaping () -> Void) {
        self.page = page
        self.context = context
        self.cancel = cancel
        _acts = State(
            initialValue: ConnectorActs(
                server: page.head.server, loader: context.source.loader, acts: context.acts,
                steps: context.steps, source: context.stepSource, job: job))
    }

    var body: some View {
        AccountChooseForm(page: page, acts: acts, context: context, cancel: cancel)
        // The way out for the wrong account: its own page has "Disconnect".
        TextLink(ConnectHereWords.notThisAccount) {
            context.navigation.open(.connector(server: page.head.server))
        }
        .onDisappear { acts.closed() }
    }
}

extension ScreenContext {
    /// Whether a picture shows an app's card with its steps open.
    fileprivate var picturesConnecting: Bool { local["connections.connecting"] == .bool(true) }
}

/// The press of a card that names an app, with the app's name in it.
struct ConnectPress: View {
    let line: [MemoryPiece]
    let press: () -> Void

    var body: some View {
        Button(action: press) { Text(MemoryLineText.drawn(line)) }
            .buttonStyle(.canvas(.ink, height: .small))
    }
}

/// The card over the message box of a chat that needs an app.
struct ChatConnectCard<Later: View>: View {
    let choice: ChoiceItem
    let app: AppNeeded
    /// The chat's sends, which "Not now" goes through. None on the reader.
    let sends: ChatSends?
    let context: ScreenContext
    let later: Later
    @State private var isOpen: Bool

    init(
        choice: ChoiceItem, app: AppNeeded, sends: ChatSends?, context: ScreenContext, later: Later
    ) {
        self.choice = choice
        self.app = app
        self.sends = sends
        self.context = context
        self.later = later
        _isOpen = State(initialValue: context.picturesConnecting)
    }

    var body: some View {
        let loader = context.source.loader
        let note = firstStepsNote(
            app.service, listed: loader.state(Calls.connectorList, ConnectorListParams()))
        AskCard(NeedsYouWords.needsYou) {
            MemoryLineText(ConnectHereWords.notConnected(app), role: .askTitle)
        } exact: {
            if isOpen {
                ConnectHereView(app: app, job: nil, context: context) { isOpen = false }
            }
        } why: {
            if !isOpen {
                MarkedTextView(choice.question, role: .askWhy, outsideLabel: ShellWords.fromOutside)
                if let note { Phrase(note, .askWhy) }
            }
        } actions: {
            if !isOpen { presses(firstSteps: note != nil) }
        }
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: loader)
    }

    private func presses(firstSteps: Bool) -> some View {
        FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            later
            Button {
                guard let sends else { return }
                Task { await sends.send(QuestionsChoiceWords.skipped.text, to: choice.id) }
            } label: {
                Text(verbatim: ConnectHereWords.notNow.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
            .disabled(sends == nil)
            ConnectPress(line: ConnectHereWords.connect(app)) {
                if firstSteps {
                    context.navigation.open(.addAccount(service: app.service))
                } else {
                    isOpen = true
                }
            }
        }
    }
}

/// The card on the page of a job that needs an app.
struct JobConnectCard: View {
    let app: AppNeeded
    let entry: AttentionEntry
    let context: ScreenContext
    @State private var acts: JobAppActs
    @State private var isOpen: Bool

    init(app: AppNeeded, job: JobId, entry: AttentionEntry, context: ScreenContext) {
        self.app = app
        self.entry = entry
        self.context = context
        _acts = State(initialValue: JobAppActs(job: job, acts: context.acts))
        _isOpen = State(initialValue: context.picturesConnecting)
    }

    var body: some View {
        AskCard(NeedsYouWords.needsYou) {
            MemoryLineText(
                app.server == nil ? ConnectHereWords.connectIt(app) : ConnectHereWords.useIt(app),
                role: .askTitle)
        } exact: {
            if isOpen {
                ConnectHereView(app: app, job: entry.job, context: context) { isOpen = false }
            }
        } why: {
            if !isOpen, let why = entry.said {
                MarkedTextView(why, role: .askWhy, outsideLabel: ShellWords.fromOutside)
            }
        } actions: {
            // The card of the owner's yes has a "Cancel" and a button of its own.
            if !isOpen, acts.useAccount?.card == nil { presses }
            MemoryAfter(
                control: acts.useAccount, zone: context.zone,
                confirm: { await acts.useAccount?.pressConfirming() })
            MemoryAfter(control: acts.goWithout, zone: context.zone)
        }
        .fixedSize(horizontal: false, vertical: true)
        .holdingRead(Calls.connectorList, ConnectorListParams(), in: context.source.loader)
        .onDisappear { acts.closed() }
    }

    private var presses: some View {
        FlowRow(spacing: Space.blocks, packedTo: .trailing) {
            LaterPress(entry: entry, context: context)
            MemoryActButton(
                ConnectHereWords.goOnWithout, height: .small,
                maySend: context.memoryMaySend(Calls.jobGoWithout), state: acts.goWithout?.state
            ) { Task { await acts.goOnWithout(app) } }
            if let server = app.server {
                MemoryActButton(
                    AccountWords.allow, kind: .ink, height: .small,
                    maySend: context.memoryMaySend(Calls.jobUseAccount),
                    state: acts.useAccount?.state
                ) { Task { await acts.use(server) } }
            } else {
                ConnectPress(line: [.words(AccountWords.connect)]) { isOpen = true }
            }
        }
    }
}
