// The pages of an account that is signed in to: choosing what Lamplighter
// may do there for the first time, the connected account, and a change to
// its tools to look over.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page with the first answers to what Lamplighter may do in an account.
struct AccountChoosePage: View {
    let page: ChoosePage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var disconnecting = false

    var body: some View {
        AccountFrame(context: context) {
            PageTitle(AccountWords.whatMayItDo)
        } action: {
            DisconnectButton(isAsked: $disconnecting, context: context)
        } content: {
            MemoryAfter(control: acts.remove, zone: context.zone)
            AccountChooseForm(page: page, acts: acts, context: context) {
                context.navigation.back()
            }
        }
        .asksToDisconnect(
            page.head, kept: page.kept, isAsked: $disconnecting, acts: acts, context: context)
    }
}

/// The first answers to what Lamplighter may do in an account, on its page or
/// in the card of what asked for the app.
struct AccountChooseForm: View {
    let page: ChoosePage
    let acts: ConnectorActs
    let context: ScreenContext
    let cancel: () -> Void
    @State private var picked = PickedAnswers()
    @State private var name: String
    @Environment(\.mostBoxHeight) private var mostBoxHeight

    init(
        page: ChoosePage, acts: ConnectorActs, context: ScreenContext,
        cancel: @escaping () -> Void
    ) {
        self.page = page
        self.acts = acts
        self.context = context
        self.cancel = cancel
        _name = State(initialValue: page.name)
    }

    var body: some View {
        if page.notAnswering {
            AccountNotAnswering(words: AccountWords.notAnswering, acts: acts, context: context)
        } else {
            // Where room is short the list scrolls, with "Allow" in sight under
            // it, and gives way to the card of the owner's yes, which says the
            // same.
            if mostBoxHeight == nil || acts.approve?.card == nil {
                TallBox { _, _ in
                } content: {
                    card.disabled(acts.isBusy)
                }
            }
            if page.tools.lines.isEmpty { Phrase(AccountWords.noTools, .note) }
            if let limit = page.limit { AccountFoot(limit, icon: .lock) }
            AllowRow(
                shown: page.shown, lines: page.tools.lines, picked: picked, name: name,
                acts: acts, context: context, cancel: cancel)
        }
    }

    private var card: some View {
        LinedCard {
            HStack(spacing: Space.inCard) {
                AccountStampView(page.head.stamp, size: .chip)
                RecordTextView(page.head.person, role: .itemTitle)
            }
            .padding(Space.inCard)
            HStack(spacing: Space.inCard) {
                Phrase(AccountWords.callIt, .itemTitle).accessibilityHidden(true)
                Spacer(minLength: 0)
                TextField(text: $name, prompt: Text(verbatim: "")) {
                    Text(verbatim: AccountWords.callIt.text)
                }
                .fieldLook()
                .frame(maxWidth: 220)
                .accessibilityLabel(Text(verbatim: AccountWords.accountName.text))
            }
            .padding(Space.inCard)
            ForEach(page.tools.lines) { line in
                ToolLineView(line: line, answer: picked.answer(of: line)) {
                    picked.pick($0, for: line)
                }
            }
        }
    }
}

extension ConnectorActs {
    /// Whether an approval, or a change to the account, is on its way or
    /// waits for the owner's yes. What is picked meanwhile would not be in it.
    fileprivate var isBusy: Bool {
        waits(approve) || waits(setAnswers) || waits(change)
    }

    private func waits<Params, Returns>(_ control: ActControl<Params, Returns>?) -> Bool {
        guard let control else { return false }
        return control.card != nil || !control.state.isAtAnEnd
    }
}

/// "Cancel" and "Allow", then the card that asks for the owner's yes.
private struct AllowRow: View {
    let shown: Hash
    /// The rows there is an answer for.
    let lines: [ToolLine]
    let picked: PickedAnswers
    /// The account's name as typed, or nil where it has no field.
    let name: String?
    let acts: ConnectorActs
    let context: ScreenContext
    let cancel: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            // The card of the owner's yes has a "Cancel" and a button of its own.
            if acts.approve?.card == nil { buttons }
            AfterAct(control: acts.approve, acts: acts, context: context)
        }
    }

    private var buttons: some View {
        HStack(spacing: Space.related) {
            if let whyOff { Phrase(whyOff, .itemDetail) }
            Spacer(minLength: 0)
            Button(action: cancel) { Text(verbatim: AccountWords.cancel.text) }
                .buttonStyle(.canvas(.line))
            MemoryActButton(
                AccountWords.allow, kind: .ink,
                maySend: context.memoryMaySend(Calls.connectorApprove),
                state: acts.approve?.state
            ) {
                let answers = picked.all(of: lines)
                Task { await acts.allow(shown: shown, answers: answers, name: typedName) }
            }
            .disabled(whyOff != nil)
        }
    }

    private var typedName: String? {
        name?.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var whyOff: AppWords? {
        if picked.allowsNothing(of: lines) { return AccountWords.nothingAllowed }
        return typedName?.isEmpty == true ? AccountWords.noName : nil
    }
}

/// The card that asks for the owner's yes to a change, and the lines after it.
private struct AfterAct<Params: Codable & Sendable, Returns: Codable & Sendable>: View {
    let control: ActControl<Params, Returns>?
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        MemoryAfter(
            control: control, zone: context.zone,
            confirm: { if let control { await acts.confirm(control) } })
    }
}

/// An account whose server does not answer, with a way to try it once more.
private struct AccountNotAnswering: View {
    let words: AppWords
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        AccountNotice(words) {
            EmptyView()
        } action: {
            MemoryActButton(
                AccountWords.tryAgain, height: .small,
                maySend: context.memoryMaySend(Calls.connectorCheck), state: acts.check?.state
            ) { Task { await acts.checkIt() } }
        }
        MemoryAfter(control: acts.check, zone: context.zone)
    }
}

/// A connected account.
struct AccountConnectedPage: View {
    let page: ConnectedPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var renewing = false
    /// The new name being typed, or nil while the field is closed.
    @State private var newName: String?
    @State private var disconnecting: Bool

    init(page: ConnectedPage, acts: ConnectorActs, context: ScreenContext) {
        self.page = page
        self.acts = acts
        self.context = context
        _disconnecting = State(
            initialValue: context.local["connections.disconnecting"] == .bool(true))
    }

    var body: some View {
        AccountFrame(context: context) {
            AccountHeading(
                head: page.head,
                mark: AccountIconButton(
                    head: page.head, acts: acts, mayChange: mayChange,
                    isOpen: context.local["connections.marking"] == .bool(true)))
        } action: {
            titleActions
        } content: {
            if renewing, let renew = page.renew {
                AccountSignInForm(page: renew, signIn: acts.signIn, context: context) {
                    await acts.connect(typed: $0, listed: context.listedAccountIds)
                }
                // The service may take the sign-in only at a later "Try again".
                .onChange(of: acts.signIn.wasTaken) {
                    if acts.signIn.wasTaken { renewing = false }
                }
                TextLink(AccountWords.cancel) { renewing = false }
            } else {
                parts
            }
        }
        .asksToDisconnect(
            page.head, kept: page.kept, isAsked: $disconnecting, acts: acts, context: context)
    }

    private var titleActions: some View {
        HStack(spacing: Space.related) {
            Button {
                newName = page.name
            } label: {
                Text(verbatim: AccountWords.rename.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
            .disabled(!mayChange)
            DisconnectButton(isAsked: $disconnecting, context: context)
        }
    }

    @ViewBuilder private var parts: some View {
        if newName != nil { nameField }
        AfterAct(control: acts.change, acts: acts, context: context)
        MemoryAfter(control: acts.remove, zone: context.zone)
        if let trouble = page.trouble {
            AccountNotAnswering(words: trouble, acts: acts, context: context)
        }
        AccountUseCard(page: page, acts: acts)
            .disabled(acts.isBusy || !mayChange)
        AccountToolsView(tools: page.tools, limit: page.limit, answer: \.answer) { answer, line in
            Task { await acts.answer(answer, for: line) }
        }
        .disabled(acts.isBusy || !context.memoryMaySend(Calls.connectorSetAnswers).sends)
        AfterAct(control: acts.setAnswers, acts: acts, context: context)
        if page.head.app.service == gitHubService, context.memoryOffered.contains("coding") {
            GitHubReposPart(context: context)
        }
        let users = jobsUsing(
            account: page.head.server,
            in: context.source.loader.state(Calls.jobList, JobListParams()))
        if !users.isEmpty {
            LabelledPart(JobsWords.usedBy) { JobsUsersNames(users: users, context: context) }
        }
        if let example = page.example {
            TryAsking(example: example) { context.navigation.openHome(writing: example) }
        }
        AccountSignInCard(page: page, acts: acts, context: context) {
            acts.signIn.pageAsks()
            renewing = true
        }
    }

    private var mayChange: Bool { context.memoryMaySend(Calls.connectorChange).sends }

    private var nameField: some View {
        NamingField(
            Binding(get: { newName ?? page.name }, set: { newName = $0 }), icon: .edit,
            label: AccountWords.accountName, hint: ChatsInOrderWords.namingHint,
            onSave: {
                let typed = newName ?? page.name
                Task { if await acts.rename(to: typed, from: page.name) { newName = nil } }
            },
            onCancel: { newName = nil })
    }
}

/// When the account is used, and whether it is its app's main one.
private struct AccountUseCard: View {
    let page: ConnectedPage
    let acts: ConnectorActs

    var body: some View {
        SettingsGroup {
            SettingsRow {
                Phrase(AccountWords.usesIt, .itemTitle)
            } control: {
                SettingsPicker(
                    shown: AccountChoices.use.shown(page.use),
                    choices: AccountChoices.uses.compactMap { use in
                        AccountChoices.use.words[use].map { (value: use, words: $0) }
                    },
                    chosen: page.use
                ) { use in
                    guard use != page.use else { return }
                    Task { await acts.use(use) }
                }
            }
            if let main = page.main { mainRow(main) }
        }
    }

    private func mainRow(_ main: MainAccount) -> some View {
        SettingsRow {
            MemoryLineText(main.title, role: .itemTitle)
        } control: {
            Toggle(
                isOn: Binding(
                    get: { main.isOn }, set: { if $0 { Task { await acts.makeMain() } } })
            ) {
                Text(MemoryLineText.drawn(main.title))
            }
            .toggleStyle(.canvasSwitch)
            .labelsHidden()
            .disabled(!main.canTurnOn)
        }
    }
}

/// A question to try, which starts a chat with it in the message box.
private struct TryAsking: View {
    let example: AppWords
    let ask: () -> Void

    var body: some View {
        HStack(spacing: Space.inCard) {
            VStack(alignment: .leading, spacing: Space.inControl) {
                Phrase(AccountWords.tryIt, .itemDetail)
                Phrase(example, .pairValue)
            }
            Spacer(minLength: 0)
            Button(action: ask) { Text(verbatim: AccountWords.ask.text) }
                .buttonStyle(.canvas(.ink, height: .small))
        }
        .padding(Space.inCard)
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill))
    }
}

/// An account's sign-in: since when, whether it works, and a new one.
private struct AccountSignInCard: View {
    let page: ConnectedPage
    let acts: ConnectorActs
    let context: ScreenContext
    /// Opens the form of a sign-in that needs something typed.
    let renew: () -> Void

    var body: some View {
        let standing = acts.signIn.pictured(context)
        LabelledPart(AccountWords.signInLabel) {
            AccountStandingNotice(standing: standing, signIn: acts.signIn)
            if standing == .waiting {
                AccountWaitCard(
                    standing: standing, page: page.signInPage, signIn: acts.signIn, now: context.now
                )
            } else {
                LinedCard {
                    TileRow {
                        Tile(.key)
                    } title: {
                        Phrase(page.signIn.title, .itemTitle)
                    } detail: {
                        if let detail = page.signIn.detail { Phrase(detail, .itemDetail) }
                    } trailing: {
                        buttons
                    }
                }
            }
            if let found = acts.check?.result?.line {
                MarkedTextView(found, role: .note, outsideLabel: ShellWords.fromOutside)
            }
            // An account that does not answer has its lines at the top.
            if page.trouble == nil { MemoryAfter(control: acts.check, zone: context.zone) }
        }
    }

    private var buttons: some View {
        HStack(spacing: Space.related) {
            if page.trouble == nil {
                MemoryActButton(
                    AccountWords.check, height: .small,
                    maySend: context.memoryMaySend(Calls.connectorCheck), state: acts.check?.state
                ) { Task { await acts.checkIt() } }
            }
            if page.signIn.canSignIn {
                Button {
                    if page.renew == nil { signInAgain() } else { renew() }
                } label: {
                    Text(
                        verbatim: (page.renew == nil
                            ? AccountWords.signInAgain : AccountWords.replaceToken).text)
                }
                .buttonStyle(.canvas(.line, height: .small))
            }
        }
    }

    private func signInAgain() {
        let listed = context.listedAccountIds
        Task { await acts.connect(typed: nil, listed: listed) }
    }
}

extension View {
    /// The question "Disconnect" asks over an account's page. Every page of an
    /// account has it, whatever state the account is in.
    func asksToDisconnect(
        _ head: AccountHead, kept: AppWords?, isAsked: Binding<Bool>, acts: ConnectorActs,
        context: ScreenContext
    ) -> some View {
        holdingJobs(in: context.source.loader)
            .overlay {
                if isAsked.wrappedValue {
                    DisconnectQuestion(
                        head: head, kept: kept, isAsked: isAsked, acts: acts, context: context)
                }
            }
    }
}

/// "Disconnect", which asks first.
struct DisconnectButton: View {
    @Binding var isAsked: Bool
    let context: ScreenContext

    var body: some View {
        Button {
            isAsked = true
        } label: {
            Text(verbatim: AccountWords.disconnect.text)
        }
        .buttonStyle(.canvas(.remove, height: .small))
        .disabled(!context.memoryMaySend(Calls.connectorRemove).sends)
    }
}

/// "Disconnect Gmail: Work?", with what it does, what it leaves, and the jobs that
/// won't run without it.
private struct DisconnectQuestion: View {
    let head: AccountHead
    let kept: AppWords?
    @Binding var isAsked: Bool
    let acts: ConnectorActs
    let context: ScreenContext

    var body: some View {
        PageQuestion {
            isAsked = false
        } title: {
            MemoryLineText(
                [.words(AccountWords.disconnect + " "), .record(head.whole), .words("?")],
                role: .askTitle)
        } line: {
            JobsLineView(
                .joined([JobsLine(AccountWords.disconnectDoes)] + more, separator: " "),
                role: .askWhy)
        } actions: {
            Button {
                isAsked = false
            } label: {
                Text(verbatim: AccountWords.cancel.text)
            }
            .buttonStyle(.canvas(.line))
            Button(action: leave) { Text(verbatim: AccountWords.disconnect.text) }
                .buttonStyle(.canvas(.remove))
        }
    }

    /// What else it removes, what still works after it, and the jobs that
    /// won't.
    private var more: [JobsLine] {
        let loader = context.source.loader
        let jobs = loader.state(Calls.jobList, JobListParams())
        let client = clientRemovedWith(
            account: head.server, in: loader.state(Calls.connectorList, ConnectorListParams()))
        return [
            client.map { JobsLine($0) }, kept.map { JobsLine($0) },
            jobsStopWithout(account: head.server, in: jobs),
        ]
        .compactMap { $0 }
    }

    private func leave() {
        isAsked = false
        let here = context.navigation.current
        Task {
            // The owner may have gone elsewhere meanwhile, and stays there.
            if await acts.disconnect(), context.navigation.current == here {
                context.navigation.back()
            }
        }
    }
}

/// What changed in an account's tools, to look over before it is used again.
struct AccountReviewPage: View {
    let page: ConnectorReviewPage
    let acts: ConnectorActs
    let context: ScreenContext
    @State private var picked = PickedAnswers()
    @State private var disconnecting = false

    var body: some View {
        AccountFrame(context: context) {
            AccountHeading(head: page.head)
        } action: {
            // The one way out when the owner does not want the change, or
            // the service cannot approve it, as with a tool that is gone.
            DisconnectButton(isAsked: $disconnecting, context: context)
        } content: {
            MemoryAfter(control: acts.remove, zone: context.zone)
            Phrase(ConnectionsWords.reviewLead, .lead)
            VStack(alignment: .leading, spacing: Space.cards) {
                if !page.changed.isEmpty {
                    LabelledPart(ConnectionsWords.whatChanged) {
                        LinedCard {
                            ForEach(page.changed) { row in
                                ReviewRowView(
                                    row: row, answer: picked.answer(of: row.line),
                                    isOpen: context.local["connections.open"]
                                        == .string(row.id)
                                ) { picked.pick($0, for: row.line) }
                            }
                        }
                    }
                }
                if !page.unchanged.lines.isEmpty {
                    AccountToolsView(
                        tools: page.unchanged, limit: nil, answer: picked.answer(of:)
                    ) { answer, line in
                        picked.pick(answer, for: line)
                    }
                }
            }
            .disabled(acts.isBusy)
            AllowRow(
                shown: page.shown, lines: stillThere, picked: picked, name: nil,
                acts: acts, context: context
            ) { context.navigation.back() }
        }
        .asksToDisconnect(
            page.head, kept: page.kept, isAsked: $disconnecting, acts: acts, context: context
        )
        // The tools changed again while the page was open: what was picked
        // for the ones before does not hold for these.
        .onChange(of: page.shown) { picked = PickedAnswers() }
    }

    private var stillThere: [ToolLine] {
        page.changed.filter { $0.change != .gone }.map(\.line) + page.unchanged.lines
    }
}

/// One tool that changed, with its answer and the words behind the change.
private struct ReviewRowView: View {
    let row: ReviewRow
    let answer: AccountAnswer
    let pick: @MainActor (AccountAnswer) -> Void
    @State private var isOpen: Bool

    /// `isOpen` is whether the words show from the start, as in a picture.
    init(
        row: ReviewRow, answer: AccountAnswer, isOpen: Bool,
        pick: @escaping @MainActor (AccountAnswer) -> Void
    ) {
        self.row = row
        self.answer = answer
        self.pick = pick
        _isOpen = State(initialValue: isOpen)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            TileRow {
                Dot(.needs)
            } title: {
                MemoryLineText(
                    [.words(row.label + " "), plainNamePiece(row.line.title)], role: .itemTitle)
            } detail: {
                if let detail = row.detail { Phrase(detail, .itemDetail) }
            } trailing: {
                HStack(spacing: Space.inCard) {
                    OpensMore(AccountWords.details, isOpen: $isOpen)
                    if row.change != .gone {
                        AnswerPicker(line: row.line, answer: answer, pick: pick)
                    }
                }
            }
            if isOpen { words }
        }
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if let approved = row.approved {
                MarkedTextView(
                    boxed: approved, role: .itemDetail,
                    outsideLabel: ConnectionsWords.approvedWording)
            }
            MarkedTextView(
                boxed: row.line.tools[0].words, role: .itemDetail,
                outsideLabel: row.approved == nil
                    ? ConnectionsWords.serversDescription : ConnectionsWords.wordingNow)
            if let note = row.changesNote { Phrase(note, .itemDetail) }
            if let changes = row.otherChanges {
                OutsideBox(from: ConnectionsWords.otherChanges) {
                    CodeBox { DiffLinesView(change: changes) }
                }
            }
        }
        .padding(.horizontal, Space.inCard)
        .padding(.bottom, Space.inCard)
    }
}
