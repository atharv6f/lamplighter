// The sheet that adds an account: the sign-in to a ChatGPT plan, or whose key
// it is, and the key. The key goes from the field's own box to the Keychain,
// and the app never shows it again.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "Add an account".
struct AccountSheet: View {
    let presses: AccountAddPresses
    /// The sign-in to the owner's ChatGPT plan. None when it is there.
    let plan: PlanSignInPresses?
    let context: ScreenContext
    /// The account is there, by its name.
    let added: (String) -> Void
    let close: () -> Void
    /// Whether the key's form is open. With no plan to sign in to there is
    /// nothing else to pick, so it is.
    @State private var isKeyOpen: Bool

    init(
        presses: AccountAddPresses, plan: PlanSignInPresses?, isKeyOpen: Bool = false,
        context: ScreenContext, added: @escaping (String) -> Void, close: @escaping () -> Void
    ) {
        self.presses = presses
        self.plan = plan
        self.context = context
        self.added = added
        self.close = close
        _isKeyOpen = State(initialValue: isKeyOpen || plan == nil)
    }

    var body: some View {
        PageSheet(
            AccountAddWords.title, cancel: isAdded ? nil : AccountAddWords.cancel, action: leave
        ) {
            if isAdded {
                PlanWelcome(usagePage: context.source.loader.planUsagePage, gotIt: leave)
            } else {
                VStack(alignment: .leading, spacing: Space.inCard) {
                    if let plan {
                        PlanSignInRow(
                            presses: plan,
                            signIn: {
                                await plan.signIn()
                                closeOnceAdded()
                            },
                            tellNow: {
                                await plan.tellNow()
                                closeOnceAdded()
                            })
                    }
                    if isKeyOpen {
                        AccountForm(presses: presses, context: context, added: added)
                    } else {
                        SetUpRow(.key, AccountAddWords.enterKey) { isKeyOpen = true }
                    }
                }
            }
        }
        // However the sheet goes away, the browser is waited for no longer.
        .onDisappear { Task { await plan?.cancel() } }
    }

    /// Whether the plan is there already, so there is nothing left to cancel.
    private var isAdded: Bool { plan?.stage == .welcome }

    /// The owner closed the sheet: with nothing added, or with the plan,
    /// which is there once its welcome is.
    private func leave() {
        plan?.gotIt()
        if plan?.stage == .added { closeOnceAdded() } else { close() }
    }

    private func closeOnceAdded() {
        if plan?.stage == .added { added(ChatGptPlan.name) }
    }
}

/// Whose key it is, and the key. The set-up draws it on a page of its own.
///
/// The companies people know best are one press away. Any other provider is
/// found by its name, and one that is not on the list by its address.
struct AccountForm: View {
    @Bindable var presses: AccountAddPresses
    let context: ScreenContext
    /// The account is there, by its name.
    let added: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inCard) {
            switch presses.picked {
            case .company(let key)?:
                companies(picked: key)
                search
            case .provider(let provider)?:
                chosen { RecordTextView(provider.title, role: .itemTitle) }
            case .address?:
                chosen { Phrase(AccountAddWords.custom, .itemTitle) }
                field(AccountAddWords.address, $presses.address, AccountAddWords.addressExample)
            case nil:
                search
            }
            // While the owner looks for a provider, the key's field would
            // still be the last one's.
            if presses.picked != nil, presses.search.isEmpty {
                AccountKey(presses: presses, context: context, added: added)
            }
        }
        .holdingRead(
            Calls.modelOtherProviders, ModelOtherProvidersParams(), in: context.source.loader)
    }

    @ViewBuilder private func companies(picked: SettingsSecret) -> some View {
        if presses.choices.count > 1 {
            Segments(
                AccountAddWords.whose,
                choices: presses.choices.map { ($0, $0.company ?? $0.words) },
                picked: picked, pick: { presses.pick(.company($0)) })
        }
    }

    /// The search for another provider, and what it found.
    @ViewBuilder private var search: some View {
        field(AccountAddWords.search, $presses.search, AccountAddWords.search)
        if !presses.search.isEmpty {
            SettingsCard {
                ForEach(providersFound(presses.search, in: others), id: \.name) { provider in
                    found {
                        presses.pick(.provider(provider))
                    } label: {
                        RecordTextView(provider.title, role: .itemTitle)
                            .frame(maxWidth: .infinity, alignment: .leading)
                        RecordTextView(provider.host, role: .said)
                    }
                }
                found {
                    presses.pick(.address)
                } label: {
                    Phrase(AccountAddWords.custom, .itemTitle)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }

    private func found(_ pick: @escaping () -> Void, @ViewBuilder label: () -> some View)
        -> some View
    {
        Button(action: pick) {
            HStack(spacing: Space.blocks) { label() }
                .lineLimit(1)
                .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }

    /// The provider that was picked, with the way back.
    private func chosen(@ViewBuilder _ name: () -> some View) -> some View {
        HStack(spacing: Space.blocks) {
            name().frame(maxWidth: .infinity, alignment: .leading)
            TextLink(AccountAddWords.change) { presses.change() }
                .disabled(presses.stage == .checking)
        }
    }

    private func field(_ name: AppWords, _ typed: Binding<String>, _ empty: AppWords) -> some View {
        TextField(text: typed, prompt: Text(verbatim: "")) { Text(verbatim: name.text) }
            .accessibilityLabel(Text(verbatim: name.text))
            .fieldLook()
            .emptyWords(empty, isEmpty: typed.wrappedValue.isEmpty)
            .disabled(presses.stage == .checking)
    }

    private var others: [OtherProvider] {
        let read = context.source.loader.state(
            Calls.modelOtherProviders, ModelOtherProvidersParams())
        guard case .loaded(let answer) = read else { return [] }
        return answer.providers
    }
}

/// The key's field, "Connect", and what became of the key.
private struct AccountKey: View {
    let presses: AccountAddPresses
    let context: ScreenContext
    let added: (String) -> Void
    @State private var box = SecretBox()
    @State private var notOpened = false
    @Environment(\.webPageOpener) private var opener

    var body: some View {
        let name = AccountAddWords.field(presses.picked)
        VStack(alignment: .leading, spacing: Space.inCard) {
            HStack(spacing: Space.related) {
                SecretField(name, box: box)
                    .emptyWords(name, isEmpty: box.isEmpty)
                    .onSubmit { connect() }
                Button(isChecking ? checking : AccountAddWords.connect.text) { connect() }
                    .buttonStyle(.canvas(.ink))
                    .disabled(!canConnect)
            }
            HStack(alignment: .top, spacing: Space.inCard) {
                said.frame(maxWidth: .infinity, alignment: .leading)
                if let page = keyPage, let opener {
                    OutLink(pageWords) {
                        Task { notOpened = await !opener.open(page) }
                    }
                }
            }
            if notOpened { Phrase(AccountAddWords.notOpened, .note) }
        }
        // Told when typing starts and when the start of a key is complete,
        // and not at every letter: the owner may pick another company between.
        .onChange(of: box.isEmpty) { tellTyped() }
        .onChange(of: SettingsSecret.modelKey(startingAs: { box.starts(with: $0) })) { tellTyped() }
    }

    private var isChecking: Bool { presses.stage == .checking }
    private var checking: String { AccountAddWords.checking.text }

    /// Whether there is enough to connect with. A server of the owner's own
    /// may take no key.
    private var canConnect: Bool {
        !isChecking && (presses.picked == .address ? !presses.address.isEmpty : !box.isEmpty)
    }

    /// What became of the key, and where it is kept until then.
    @ViewBuilder private var said: some View {
        switch presses.stage {
        case .ready, .checking, .added: Phrase(AccountAddWords.kept, .itemDetail)
        case .rejected: Outcome(.fail, AccountAddWords.rejected(presses.picked))
        case .keyNeeded: Outcome(.fail, AccountAddWords.keyNeeded)
        case .notAnAddress: Outcome(.fail, AccountAddWords.notAnAddress)
        case .noModels: Outcome(.fail, AccountAddWords.noModels)
        case .notSaved(let outcome):
            switch outcome.saying {
            case .words(let words)?: Outcome(.fail, words)
            case .message(let message)?: RecordTextView(message, role: .note)
            case nil: Outcome(.fail, AccountAddWords.notSaved)
            }
        case .notTold:
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(AccountAddWords.notTold, .note)
                TextLink(AccountAddWords.checkNow) {
                    Task {
                        await presses.tellNow()
                        closeOnceAdded()
                    }
                }
            }
        }
    }

    /// The page where the provider makes a key, or its own page about its
    /// models, as the service names it.
    private var keyPage: String? {
        switch presses.picked {
        case .company(let key)?:
            let loader = context.source.loader
            let read = loader.state(Calls.modelProviders, ModelProvidersParams())
            guard case .loaded(let answer) = read else { return nil }
            return answer.providers.first { $0.name == key.rawValue }?.keyPage
        case .provider(let provider)?: return provider.page
        case .address?, nil: return nil
        }
    }

    private var pageWords: AppWords {
        if case .provider? = presses.picked { return AccountAddWords.documentation }
        return AccountAddWords.getKey
    }

    /// Emptying the field, as "Connect" does, is not typing.
    private func tellTyped() {
        guard !box.isEmpty else { return }
        presses.typed(startsWith: { box.starts(with: $0) })
    }

    private func connect() {
        guard canConnect else { return }
        let typed = box.take()
        Task {
            await presses.connect(typed)
            closeOnceAdded()
        }
    }

    private func closeOnceAdded() {
        if presses.stage == .added { added(presses.name) }
    }
}
