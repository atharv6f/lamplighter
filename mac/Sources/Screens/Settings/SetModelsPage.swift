// The models page: the main model and its backup, the accounts, and the
// models on this Mac. Adding an account or a model never changes which model
// answers: the owner does that in the first group, or when the page asks
// about an account just added.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The models page.
struct SetModelsPage: View {
    let context: ScreenContext
    @State private var presses: SetModelsPresses
    @State private var account: AccountAddPresses?
    /// The sign-in to a ChatGPT plan, while the sheet offers it.
    @State private var plan: PlanSignInPresses?
    @State private var model: ModelAddPresses?
    @State private var rename: ModelRename
    /// How new chats are answered.
    @State private var newChats: NewChatsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsModels) { _, _, context in
        AnyView(SetModelsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    /// The page, at rest, or in a picture with what its fixture has open.
    init(context: ScreenContext) {
        self.context = context
        let presses = SetModelsPresses(
            acts: context.acts, steps: context.steps, source: context.stepSource)
        let plan = PlanSignInPresses(
            acts: context.acts, steps: context.steps, source: context.stepSource,
            switches: context.switches, stage: context.planStage)
        switch context.local[Self.open] {
        case .string("main"): presses.flipList(of: .main)
        case .string("backup"): presses.flipList(of: .backup)
        case .string("account"):
            _plan = State(initialValue: plan)
            _account = State(initialValue: Self.accountPresses(SettingsSecret.modelKeys, context))
        case .string("search"):
            let account = Self.accountPresses(SettingsSecret.modelKeys, context)
            account.search = "ai"
            _account = State(initialValue: account)
        case .string("custom"):
            let account = Self.accountPresses(SettingsSecret.modelKeys, context)
            account.pick(.address)
            _account = State(initialValue: account)
        case .string("model"):
            _model = State(initialValue: Self.modelPresses(context))
        case .string("added"): presses.accountAdded(SettingsSecret.openai.rawValue)
        case .array(let test):
            // The test results of a model, by its app and its name there.
            if case .string(let app)? = test.first, case .string(let name)? = test.last {
                presses.openTest(of: ModelOnThisMac(app: ModelApp(rawValue: app), name: name))
            }
        default: break
        }
        _presses = State(initialValue: presses)
        let rename = ModelRename(acts: context.acts, loader: context.source.loader)
        if case .array(let open) = context.local[Self.renaming],
            case .string(let model)? = open.first, case .string(let name)? = open.last
        {
            rename.begin(ModelNames(model: .named(model), own: name, given: nil))
        }
        _rename = State(initialValue: rename)
        _newChats = State(
            initialValue: NewChatsPresses(acts: context.acts, loader: context.source.loader))
    }

    /// What a picture's fixture names for the part of the page that is open.
    private static let open = "settings.models_open"
    /// The model whose name a picture's fixture draws as a field, by its name in
    /// the settings, and what is typed there.
    private static let renaming = "settings.renaming_model"

    var body: some View {
        let loader = context.source.loader
        let state = setModelsState(
            SetModelsInputs(
                state: context.state, facts: context.source.store.facts, loader: loader),
            presses: presses)
        PlacePage(SetModelsWords.title, width: .settings) {
            switch state {
            case .loading: EmptyView()
            case .couldNotRead: SettingsNotRead { readAgain() }
            case .listed(let listed):
                SetModelsNewChats(
                    listed: listed, presses: presses, newChats: newChats, context: context
                )
                // Its list opens over the groups below.
                .zIndex(1)
                SetModelsAccounts(
                    listed: listed, presses: presses, context: context,
                    add: {
                        plan =
                            listed.offersPlan
                            ? PlanSignInPresses(
                                acts: context.acts, steps: context.steps,
                                source: context.stepSource, switches: context.switches) : nil
                        account = Self.accountPresses(listed.canAdd, context)
                    })
                SetModelsOnThisMac(
                    listed: listed, presses: presses, rename: rename, context: context,
                    add: { model = Self.modelPresses(context) },
                    readAgain: { readAgain() })
            }
        }
        .holdingRead(Calls.modelProviders, ModelProvidersParams(), in: loader)
        .holdingRead(Calls.secretList, SecretListParams(), in: loader)
        .holdingRead(Calls.modelOnApps, ModelOnAppsParams(), in: loader)
        .holdingRead(Calls.modelDownloads, ModelDownloadsParams(), in: loader)
        .holdingRead(Calls.modelTests, ModelTestsParams(), in: loader)
        .holdingRead(Calls.settingsGet, SettingsGetParams(), in: loader)
        .task {
            // Nothing tells of an app the owner opens or a model it adds.
            await loader.sendAgainUntilCancelled(
                Calls.modelOnApps, ModelOnAppsParams(), every: 5)
        }
        .windowSheet(account) { adding in
            AccountSheet(
                presses: adding, plan: plan, context: context,
                added: { name in
                    account = nil
                    presses.accountAdded(name)
                },
                close: { account = nil })
        }
        .windowSheet(model) { adding in
            ModelSheet(
                presses: adding, context: context, started: { model = nil },
                added: {
                    model = nil
                    Task { await loader.tryAgain(Calls.modelOnApps, ModelOnAppsParams()) }
                },
                close: { model = nil })
        }
        .windowSheet(results(in: state)) { results in
            LocalModelTestSheet(
                results: results,
                testAgain: {
                    guard let model = presses.testOpen else { return }
                    Task { await presses.startTest(of: model) }
                },
                close: { presses.closeTest() })
        }
        .onDisappear {
            presses.leave()
            rename.leave()
            newChats.leave()
        }
    }

    private func results(in state: SetModelsState) -> LocalModelTestResults? {
        guard case .listed(let listed) = state else { return nil }
        return listed.testResults
    }

    private static func accountPresses(_ choices: [SettingsSecret], _ context: ScreenContext)
        -> AccountAddPresses
    {
        AccountAddPresses(
            choices: choices, acts: context.acts, steps: context.steps,
            source: context.stepSource)
    }

    private static func modelPresses(_ context: ScreenContext) -> ModelAddPresses {
        ModelAddPresses(acts: context.acts, steps: context.steps, source: context.stepSource)
    }

    private func readAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.modelList, ModelListParams()) }
        Task { await loader.tryAgain(Calls.modelProviders, ModelProvidersParams()) }
        Task { await loader.tryAgain(Calls.secretList, SecretListParams()) }
        Task { await loader.tryAgain(Calls.modelOnApps, ModelOnAppsParams()) }
        Task { await loader.tryAgain(Calls.modelDownloads, ModelDownloadsParams()) }
        Task { await loader.tryAgain(Calls.modelTests, ModelTestsParams()) }
    }
}

/// How a new chat starts: its models, how much they think and how long they
/// answer, then the way to all models.
private struct SetModelsNewChats: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let newChats: NewChatsPresses
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            SettingsGroup(SetModelsWords.newChats) {
                SetModelsMain(listed: listed, presses: presses, context: context)
                if let settings { how(settings) }
                if listed.backup != nil {
                    SetModelsBackup(listed: listed, presses: presses, context: context)
                }
                SettingsLinkRow(AllModelsWords.title) {
                    context.navigation.open(.settings(.allModels))
                }
            }
            // An open list covers what is said below it.
            .zIndex(1)
            SetModelsUsesAfter(listed: listed, presses: presses, context: context)
            if let saving = newChats.how {
                SettingsActAfter(
                    control: saving, zone: context.zone,
                    confirm: { await saving.pressConfirming() })
            }
        }
    }

    private var settings: OwnerSettings? {
        context.source.loader.state(Calls.settingsGet, SettingsGetParams()).answer?.settings
    }

    private var maySave: Bool {
        context.state.maySend(Calls.settingsSet.row, offered: context.source.store.facts).sends
    }

    @ViewBuilder private func how(_ settings: OwnerSettings) -> some View {
        SettingsRow(SetModelsWords.thinking) {
            SettingsPicker(
                shown: AnswerMenuWords.thinkingLevel.shown(settings.defaultThinking),
                choices: pickerChoices(Thinking.known, AnswerMenuWords.thinkingLevel),
                chosen: settings.defaultThinking
            ) { level in Task { await newChats.save(thinking: level) } }
            .disabled(!maySave)
        }
        SettingsRow(SetModelsWords.answers) {
            SettingsPicker(
                shown: AnswerMenuWords.answerStyle.shown(settings.defaultAnswers),
                choices: pickerChoices(AnswerStyle.known, AnswerMenuWords.answerStyle),
                chosen: settings.defaultAnswers
            ) { style in Task { await newChats.save(answers: style) } }
            .disabled(!maySave)
        }
    }
}

/// The main model and the backup, each with its list, as the set-up's last
/// page draws them.
struct SetModelsUses: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            SettingsGroup {
                SetModelsMain(listed: listed, presses: presses, context: context)
                if listed.backup != nil {
                    SetModelsBackup(listed: listed, presses: presses, context: context)
                }
            }
            // An open list covers what is said below it.
            .zIndex(1)
            SetModelsUsesAfter(listed: listed, presses: presses, context: context)
        }
    }
}

/// The row of the main model.
private struct SetModelsMain: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        SettingsRow(SetModelsWords.main) {
            SetModelsUsePicker(
                use: .main, title: SetModelsWords.main, held: listed.main, listed: listed,
                presses: presses, context: context)
        }
    }
}

/// The row of the backup.
private struct SetModelsBackup: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        if let backup = listed.backup {
            SettingsRow(
                SetModelsWords.backup,
                detail: listed.asksBeforeBackup
                    ? SetModelsWords.backupAsks : SetModelsWords.backupDetail
            ) {
                SetModelsUsePicker(
                    use: .backup, title: SetModelsWords.backup, held: backup, listed: listed,
                    presses: presses, context: context)
            }
        }
    }
}

/// A use's model at the right of its row, with a mark that opens the models.
private struct SetModelsUsePicker: View {
    let use: ModelUse
    let title: AppWords
    let held: SetModelsUse
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        if let progress = held.progress { Phrase(progress, .note) }
        if listed.choose.drawn {
            Button {
                presses.flipList(of: use)
            } label: {
                name
            }
            .buttonStyle(.settingChoice)
            .disabled(!listed.choose.sends)
            .accessibilityHint(Text(verbatim: title.text))
            .menuOverPage(isOpen: presses.picking == use) {
                if let list = listed.list {
                    ModelPickMenu(list: list, presses: presses, pick: pick)
                }
            }
        } else {
            name
        }
    }

    @ViewBuilder private var name: some View {
        if let name = held.name {
            SettingsRecord(name, role: .settingValue)
        } else {
            Phrase(SetModelsWords.none, .settingValue)
        }
    }

    private func pick(_ pick: ModelPick) {
        guard let mark = ModelsMark(context.source.loader) else { return }
        Task {
            await presses.pick(pick, shownRev: mark.rev, stillAsShown: mark.stillAsShown)
        }
    }
}

/// Why no model can be picked now, and the answer to the last pick.
private struct SetModelsUsesAfter: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext

    var body: some View {
        if case .disabled(let state) = listed.choose {
            Phrase(state.controlsOffWords, .note)
        }
        ModelUseAfter(presses: presses, zone: context.zone)
    }
}

/// The answer to the last act that gave a use a model, with the card the
/// service asks for.
struct ModelUseAfter: View {
    let presses: SetModelsPresses
    let zone: DrawingZone

    var body: some View {
        switch presses.last {
        case .assign?: answer(presses.assign)
        case .assignFromApp?: answer(presses.assignFromApp)
        case .assignFromAccount?: answer(presses.assignFromAccount)
        case .download?, .cancelDownload?, .deleteFile?, .test?, .stopTest?, nil: EmptyView()
        }
    }

    @ViewBuilder private func answer<Params, Returns>(_ control: ActControl<Params, Returns>?)
        -> some View
    {
        if let control {
            if control.state == .sending { CheckingNote() }
            SettingsActAfter(
                control: control, zone: zone, confirm: { await control.pressConfirming() })
        }
    }
}

/// Said once an answer takes more than a second: an account's model is tried
/// before it is used, which can take twenty.
private struct CheckingNote: View {
    @State private var isLong = false

    var body: some View {
        // A stack, since a group with nothing in it runs no task.
        HStack(spacing: 0) {
            if isLong { Phrase(AccountAddWords.checking, .note) }
        }
        .task { isLong = (try? await Task.sleep(for: .seconds(1))) != nil }
    }
}

/// The accounts, "Add an account", and the question about one just added.
private struct SetModelsAccounts: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let context: ScreenContext
    let add: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if !listed.accounts.isEmpty || listed.addAccount {
                SettingsGroup(SetModelsWords.accounts) {
                    ForEach(listed.accounts, id: \.name) { account in
                        row(account)
                        if case .drawn(let stage) = account.remove, stage != .atRest {
                            card(account, stage)
                        }
                        if account.notTold { notTold(account.name) }
                    }
                    if listed.addAccount {
                        AddRow(SetModelsWords.addAccount, action: add)
                    }
                }
            }
            if let newest = listed.newest { question(newest) }
        }
    }

    private func row(_ account: SetModelsAccount) -> some View {
        HStack(spacing: Space.blocks) {
            IconView(account.isPlan ? .talk : .key, size: .size16).foregroundStyle(Palette.ink3)
            AccountTitleView(account.title, role: .settingName)
                .frame(maxWidth: .infinity, alignment: .leading)
            if !account.isRejected {
                Phrase(account.use, .settingValue)
            } else if account.isPlan {
                Outcome(.fail, SetModelsWords.signedOut)
                if listed.offersPlan { word(SetModelsWords.signIn, action: add) }
            } else {
                Outcome(.fail, SetModelsWords.rejected)
            }
            if case .drawn(let stage) = account.remove {
                word(SetModelsWords.remove) { presses.askRemove(account.name) }
                    .disabled(stage == .asking || stage == .running)
                    .accessibilityHint(Text(AccountTitleView.drawn(account.title)))
            }
        }
    }

    private func card(_ account: SetModelsAccount, _ stage: SettingsStepStage) -> some View {
        SettingsStepAfter(
            stage: stage,
            words: account.isPlan
                ? SettingsStepWords(
                    card: SetModelsWords.signOutCard, confirm: SetModelsWords.signOut,
                    running: SetModelsWords.signingOut, done: SetSecretsWords.removed)
                : SettingsStepWords(
                    card: SetModelsWords.removeCard(account.title),
                    confirm: SetModelsWords.remove, running: SetModelsWords.removing,
                    done: SetSecretsWords.removed),
            confirm: { await presses.removeAccount(account.name) },
            cancel: { presses.keepAccount(account.name) })
    }

    private func notTold(_ name: String) -> some View {
        HStack(spacing: Space.blocks) {
            Phrase(SetSecretsWords.notTold, .note)
            TextLink(SetSecretsWords.tellNow) { Task { await presses.tellNow(name) } }
                .disabled(!listed.choose.sends)
        }
    }

    /// Asks whether the newest model of the account just added answers from
    /// now on.
    private func question(_ newest: ModelPickRow) -> some View {
        HStack(spacing: Space.blocks) {
            HStack(spacing: Space.inControl) {
                Phrase(SetModelsWords.useBefore, .settingName)
                if let name = newest.name { SettingsRecord(name, role: .settingName) }
                Phrase(SetModelsWords.useAfter, .settingName)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            TextLink(SetModelsWords.notNow) { answer(nil) }
            Button(SetModelsWords.switchTo.text) { answer(newest.pick) }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!listed.choose.sends)
        }
        .padding(Space.inCard)
        .overlay(RoundedRectangle(cornerRadius: Radius.card).strokeBorder(Palette.line))
    }

    private func answer(_ pick: ModelPick?) {
        guard let mark = ModelsMark(context.source.loader) else { return }
        Task {
            await presses.answerNewest(pick, shownRev: mark.rev, stillAsShown: mark.stillAsShown)
        }
    }
}

/// The models on this Mac, and "Add a model".
private struct SetModelsOnThisMac: View {
    let listed: SetModelsListed
    let presses: SetModelsPresses
    let rename: ModelRename
    let context: ScreenContext
    let add: () -> Void
    let readAgain: () -> Void
    /// The model whose menu is open. Its row may move as the models are read
    /// again, so it is not held by its place.
    @State private var menu: SetModelsLocal?

    init(
        listed: SetModelsListed, presses: SetModelsPresses, rename: ModelRename,
        context: ScreenContext, add: @escaping () -> Void, readAgain: @escaping () -> Void
    ) {
        self.listed = listed
        self.presses = presses
        self.rename = rename
        self.context = context
        self.add = add
        self.readAgain = readAgain
        if case .string(let name) = context.local[Self.openMenu] {
            let open = listed.onThisMac.first { $0.names?.model == .named(name) }
            _menu = State(initialValue: open)
        }
    }

    /// The model whose menu a picture's fixture draws open, by its name in the
    /// settings.
    private static let openMenu = "settings.model_menu"

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            if !listed.onThisMac.isEmpty || listed.addModel {
                SettingsGroup(SetModelsWords.onThisMac) {
                    ForEach(listed.onThisMac.indices, id: \.self) { index in
                        let model = listed.onThisMac[index]
                        row(model)
                        if case .delete(let name)? = model.act, presses.deleting == name { card }
                    }
                    if listed.addModel { AddRow(SetModelsWords.addModel, action: add) }
                }
            }
            if listed.macNotRead { SettingsNotRead { readAgain() } }
            after
            ModelUseAfter(presses: rename.adding, zone: context.zone)
            answer(rename.act)
        }
        // The settings name a model to rename once its card was answered.
        .onChange(of: rename.adding.isGiven) { Task { await rename.added() } }
    }

    private func row(_ model: SetModelsLocal) -> some View {
        HStack(spacing: Space.blocks) {
            IconView(.thisMac, size: .size16).foregroundStyle(Palette.ink3)
            VStack(alignment: .leading, spacing: Space.inControl) {
                if let names = model.names, isRenaming(model) {
                    ModelNameField(rename: rename, names: names)
                } else {
                    SettingsRecord(model.name, role: .settingName)
                    if let names = model.names, names.given != nil {
                        SettingsRecord(RecordText(names.own), role: .note)
                    }
                }
                if let why = model.why ?? model.test?.note { Phrase(why, .note) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let test = model.test, let progress = test.progress {
                Phrase(progress, .settingValue)
                word(LocalModelTestWords.stop) {
                    Task { await presses.endTest(of: test.model) }
                }
                .disabled(!test.mayPress)
            } else {
                if let place = model.place { Phrase(place, .settingValue) }
                controls(model)
            }
        }
    }

    @ViewBuilder private func controls(_ model: SetModelsLocal) -> some View {
        switch model.act {
        case .cancel(let name)?:
            word(SetModelsWords.cancel) { Task { await presses.cancel(name) } }
        case .again(let repo, let file, let name)?:
            word(SetModelsWords.tryAgain) {
                Task { await presses.downloadAgain(repo: repo, file: file) }
            }
            word(SetModelsWords.remove) { Task { await presses.cancel(name) } }
        case .delete(let name)?: more(model, delete: name)
        case nil: more(model, delete: nil)
        }
    }

    /// The row's dots, with its menu under them while it is open. A row with
    /// nothing to choose has none, nor has one whose name is being typed.
    @ViewBuilder private func more(_ model: SetModelsLocal, delete file: String?) -> some View {
        if (model.names != nil || model.test != nil || file != nil) && !isRenaming(model) {
            IconButton(.more, SetModelsWords.more) { menu = menu == model ? nil : model }
                .menuOverPage(isOpen: menu == model) {
                    PageMenu(close: { menu = nil }) {
                        if let test = model.test { entry(of: test) }
                        if let names = model.names {
                            MenuEntry(SetModelsWords.rename) {
                                menu = nil
                                rename.begin(names)
                            }
                        }
                        if let file {
                            MenuEntry(SetModelsWords.delete) {
                                menu = nil
                                presses.askDelete(file)
                            }
                        }
                    }
                }
                // The room to press round the dots makes the row no taller, and
                // the dots end where the other rows' words do.
                .padding(-Space.related)
        }
    }

    /// Opens the test's results, or starts a test when there are none.
    @ViewBuilder private func entry(of test: LocalModelTestLine) -> some View {
        if test.hasResults {
            MenuEntry(LocalModelTestWords.results) {
                menu = nil
                presses.openTest(of: test.model)
            }
        } else {
            MenuEntry(LocalModelTestWords.test) {
                menu = nil
                Task { await presses.startTest(of: test.model) }
            }
            .disabled(!test.mayPress)
        }
    }

    private func isRenaming(_ model: SetModelsLocal) -> Bool {
        model.names.map { $0.model == rename.renaming } ?? false
    }

    private var card: some View {
        SettingsStepAfter(
            stage: .asking,
            words: SettingsStepWords(
                card: SetModelsWords.deleteCard, confirm: SetModelsWords.delete,
                running: SetModelsWords.removing, done: SetSecretsWords.removed),
            confirm: { await presses.delete() }, cancel: { presses.keepFile() })
    }

    /// The answer to the last press on a model here.
    @ViewBuilder private var after: some View {
        switch presses.last {
        case .download?: answer(presses.download)
        case .cancelDownload?: answer(presses.cancelDownload)
        case .deleteFile?: answer(presses.deleteFile)
        case .test?: answer(presses.test)
        case .stopTest?: answer(presses.stopTest)
        case .assign?, .assignFromApp?, .assignFromAccount?, nil: EmptyView()
        }
    }

    @ViewBuilder private func answer<Params, Returns>(_ control: ActControl<Params, Returns>?)
        -> some View
    {
        if let control {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }
}

/// A model's name as a field: Return saves, Escape cancels, and the line
/// under it says so. Empty, it shows the model's own name, which saving it
/// so gives back.
private struct ModelNameField: View {
    @Bindable var rename: ModelRename
    let names: ModelNames
    @FocusState private var isTyping: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            TextField(text: $rename.typed, prompt: Text(verbatim: "")) {
                Text(verbatim: SetModelsWords.modelName.text)
            }
            .labelsHidden()
            .fieldLook()
            .overlay(alignment: .leading) {
                if rename.typed.isEmpty {
                    RecordTextView(RecordText(names.own), role: .pairName)
                        .padding(.horizontal, Space.inCard)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
            .focused($isTyping)
            .takesTheKeyboard($isTyping)
            .accessibilityLabel(Text(verbatim: SetModelsWords.modelName.text))
            .onSubmit { Task { await rename.save(names) } }
            .onExitCommand { rename.cancel() }
            Phrase(ChatsInOrderWords.namingHint, .menuHint)
        }
    }
}

/// Something to do to the row it ends.
@MainActor private func word(_ words: AppWords, action: @escaping () -> Void) -> some View {
    Button(words.text, action: action).buttonStyle(.settingWord)
}

/// The last row of a group, which adds one more to it.
struct AddRow: View {
    let words: AppWords
    let action: () -> Void

    init(_ words: AppWords, action: @escaping () -> Void) {
        self.words = words
        self.action = action
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.blocks) {
                IconView(.plus, size: .size16).foregroundStyle(Palette.ink3)
                Phrase(words, .settingName)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Chevron()
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.row))
    }
}
