// The permissions page: the mode a new chat starts in, the owner's rules
// with what each decides, "Add a rule" with its form, the rules the service
// offers, the three fixed rules, when the stronger confirmation is asked,
// and the standing instructions. A new or offered rule is tried first, on
// its own page, before it is added.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The permissions page.
struct SetPermissionsPage: View {
    let context: ScreenContext
    @State private var presses: SetPermissionsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsPermissions) { _, _, context in
        AnyView(SetPermissionsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(
            initialValue: SetPermissionsPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let settings = loader.state(Calls.settingsGet, SettingsGetParams())
        let state = setPermissionsState(
            SetPermissionsInputs(
                state: context.state, settings: settings,
                rules: loader.state(Calls.ruleList, RuleListParams()),
                instructions: loader.state(Calls.instructionsGet, InstructionsGetParams()),
                facts: context.source.store.facts,
                ruleTryOpens: context.opens(.settings(.ruleTry(nil)))),
            presses: presses)
        PlacePage(SetPermissionsWords.title) {
            SetPermissionsModeGroup(
                mode: state.mode, settings: settings, presses: presses, context: context)
            SetPermissionsRulesGroups(rules: state.rules, presses: presses, context: context)
            SetPermissionsStronger(note: SetPermissionsWords.strongerNote)
            SetPermissionsInstructionsGroup(
                instructions: state.instructions, presses: presses, context: context)
            if context.opens(.questionHistory) {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(LookingBackWords.pastQuestionsTitle, .itemTitle) },
                        detail: { Phrase(LookingBackWords.pastQuestionsLink, .itemDetail) },
                        action: { context.navigation.open(.questionHistory) })
                }
            }
        }
        .holdingRead(Calls.ruleList, RuleListParams(), in: loader)
        .holdingRead(Calls.instructionsGet, InstructionsGetParams(), in: loader)
        .onDisappear {
            presses.mode?.leave()
            presses.put?.leave()
            presses.remove?.leave()
            presses.instructions?.leave()
        }
    }
}

/// "A new chat starts in": the mode, what it does, and its menu.
private struct SetPermissionsModeGroup: View {
    let mode: SetPermissionsMode
    let settings: ReadState<SettingsGetReturns>
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup(note: SetPermissionsWords.modeNote) {
            SettingsRow(
                title: { Phrase(SetPermissionsWords.newChat, .itemTitle) },
                detail: { if let detail = mode.detail { Phrase(detail, .itemDetail) } },
                control: { control })
        }
        if case .disabled(let off) = mode.pick {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.mode {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }

    @ViewBuilder private var control: some View {
        if let picked = mode.picked, case .loaded(let answer) = settings {
            if mode.pick.sends, mode.act != .sending {
                let loader = context.source.loader
                let rev = answer.rev
                SettingsPicker(
                    shown: picked,
                    choices: pickerChoices(PermissionMode.known, SharedWords.permissionMode),
                    chosen: answer.settings.defaultMode
                ) { chosen in
                    Task {
                        await presses.pickMode(chosen, shownRev: rev) {
                            guard
                                case .loaded(let now) = loader.state(
                                    Calls.settingsGet, SettingsGetParams())
                            else { return false }
                            return now.rev == rev
                        }
                    }
                }
            } else {
                SettingsShown(picked, role: .said)
            }
        }
    }
}

/// "Your rules" with "Add a rule", the rules offered, and the fixed rules.
private struct SetPermissionsRulesGroups: View {
    let rules: SetPermissionsRules
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        // The form lives with the window, not this page, so it is still as
        // typed when "Try a rule" goes back here.
        @Bindable var window = SettingsWindow.of(context.navigation)
        switch rules {
        case .loading: EmptyView()
        case .couldNotRead:
            SettingsNotRead {
                Task { await context.source.loader.tryAgain(Calls.ruleList, RuleListParams()) }
            }
        case .listed(let listed):
            SettingsGroup(SetPermissionsWords.yourRules, note: SetPermissionsWords.rulesNote) {
                ForEach(listed.rules.indices, id: \.self) { index in
                    SetPermissionsRuleRow(
                        rule: listed.rules[index], change: listed.change,
                        busy: listed.act == .sending, presses: presses, context: context
                    )
                }
                if listed.addRule {
                    // The form opens in place, so the arrow turns down while it is
                    // open, as a row that opens another page never does.
                    Button {
                        window.addingRule.toggle()
                    } label: {
                        SettingsRow(
                            title: { Phrase(SetPermissionsWords.addRule, .itemTitle) },
                            detail: { Phrase(SetPermissionsWords.addRuleDetail, .itemDetail) },
                            control: {
                                Chevron().rotationEffect(.degrees(window.addingRule ? 90 : 0))
                            }
                        )
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.press(.row))
                    if window.addingRule {
                        SetPermissionsRuleFormView(form: $window.ruleForm) {
                            if let tried = presses.tryRule(window.ruleForm, taken: listed.ids) {
                                context.navigation.open(.settings(.ruleTry(tried)))
                            }
                        }
                    }
                }
            }
            if case .disabled(let off) = listed.change {
                Phrase(off.controlsOffWords, .note)
            }
            if let put = presses.put {
                SettingsActAfter(
                    control: put, zone: context.zone, confirm: { await presses.confirmRule() })
            }
            if let remove = presses.remove {
                SettingsActAfter(
                    control: remove, zone: context.zone, confirm: { await presses.confirmRule() })
            }
            if !listed.offered.isEmpty {
                RowGroup(SetPermissionsWords.offered) {
                    ForEach(listed.offered.indices, id: \.self) { index in
                        let offered = listed.offered[index]
                        ListRow(
                            title: {
                                SettingsRuleLine(shown: offered.shown, decision: offered.decision)
                            },
                            trailing: {
                                if listed.addRule, let tried = presses.tryOffered(offered.ref) {
                                    Button(SetPermissionsWords.tryIt.text) {
                                        context.navigation.open(.settings(.ruleTry(tried)))
                                    }
                                    .buttonStyle(.canvas(.line, height: .small))
                                }
                            })
                    }
                }
            }
            RowGroup(SetPermissionsWords.fixed, note: SetPermissionsWords.fixedNote) {
                ForEach(listed.fixed.indices, id: \.self) { index in
                    ListRow(title: {
                        MarkedTextView(
                            listed.fixed[index], role: .itemTitle,
                            outsideLabel: ShellWords.fromOutside)
                    })
                }
            }
        }
    }
}

/// One of the owner's rules: what it is for, what it decides, and its
/// removal.
private struct SetPermissionsRuleRow: View {
    let rule: SetPermissionsRule
    let change: MaySend
    let busy: Bool
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        SettingsRow(
            title: { what },
            control: {
                HStack(spacing: Space.blocks) {
                    if change.sends, !busy, let current = decision {
                        SettingsPicker(
                            shown: rule.decision,
                            choices: pickerChoices(
                                SettingsRuleWords.decisions, SettingsRuleWords.decision),
                            chosen: current
                        ) { picked in
                            Task {
                                await presses.decide(
                                    picked, for: rule.ref, stillAsShown: stillAsShown)
                            }
                        }
                        TextLink(SetPermissionsWords.removeRule, icon: .delete) {
                            Task { await presses.removeRule(rule.ref, stillAsShown: stillAsShown) }
                        }
                    } else {
                        SettingsShown(rule.decision, role: .said)
                    }
                }
            })
    }

    /// What the rule is for, with a command's words drawn as code and a
    /// tool by its plain name.
    @ViewBuilder private var what: some View {
        switch rule.shown {
        case .command(let words):
            HStack(spacing: Space.inControl) {
                Phrase(SettingsRuleWords.runCommand, .itemTitle)
                RecordTextView(words, role: .itemTitle)
            }
        case .tool(let name):
            HStack(spacing: Space.inControl) {
                Phrase(SettingsRuleWords.useTool, .itemTitle)
                PlainNameView(name, role: .itemTitle)
            }
        case .kind(let kind): SettingsShown(kind, role: .itemTitle)
        }
    }

    /// The decision as a value the menu ticks, when the app has words for it.
    private var decision: Decision? {
        SettingsRuleWords.decisions.first { SettingsRuleWords.decision.shown($0) == rule.decision }
    }

    /// Whether the rules still have the draft the page drew.
    private var stillAsShown: @MainActor () -> Bool {
        let loader = context.source.loader
        let shown = rule.ref
        return {
            guard case .loaded(let now) = loader.state(Calls.ruleList, RuleListParams())
            else { return false }
            return shown.isDrawn(from: now)
        }
    }
}

/// "Add a rule": what it is for, its words or kind, what it decides, and
/// "Try it".
private struct SetPermissionsRuleFormView: View {
    @Binding var form: SettingsRuleForm
    let tryIt: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(spacing: Space.blocks) {
                Phrase(SetPermissionsWords.isFor, .detailName)
                SettingsPicker(
                    shown: .words(SettingsRuleWords.formKind[form.kind] ?? ""),
                    choices: SettingsRuleForm.Kind.allCases.map {
                        (value: $0, words: SettingsRuleWords.formKind[$0] ?? "")
                    },
                    chosen: form.kind
                ) { form.kind = $0 }
                switch form.kind {
                case .command:
                    TextField(
                        (SettingsRuleWords.formKind[form.kind] ?? "").text, text: $form.typed
                    )
                    .fieldLook()
                    .frame(width: 220)
                    .takesTheKeysAsItOpens()
                case .tool:
                    TextField(SettingsRuleWords.findTool.text, text: $form.typed)
                        .fieldLook()
                        .frame(width: 220)
                        .takesTheKeysAsItOpens()
                case .kind:
                    SettingsPicker(
                        shown: SettingsRuleWords.kind.shown(form.actionClass),
                        choices: pickerChoices(ActionClass.known, SettingsRuleWords.kind),
                        chosen: form.actionClass
                    ) { form.actionClass = $0 }
                }
            }
            if form.kind == .tool {
                SetPermissionsToolsFound(form: $form)
            }
            HStack(spacing: Space.blocks) {
                Phrase(SetPermissionsWords.decides, .detailName)
                SettingsPicker(
                    shown: SettingsRuleWords.decision.shown(form.decision),
                    choices: pickerChoices(
                        SettingsRuleWords.decisions, SettingsRuleWords.decision),
                    chosen: form.decision
                ) { form.decision = $0 }
                Spacer()
                Button(SetPermissionsWords.tryIt.text) { tryIt() }
                    .buttonStyle(.canvas(.ink, height: .small))
                    .disabled(!form.canTry)
            }
        }
        .padding(
            EdgeInsets(
                top: Space.blocks, leading: Space.inCard, bottom: Space.inCard,
                trailing: Space.inCard))
    }
}

/// The tools the typed words find, each pressed to pick it; or, when they
/// find none, how a connector's tool is named.
private struct SetPermissionsToolsFound: View {
    @Binding var form: SettingsRuleForm

    var body: some View {
        let found = form.toolsFound
        if !found.isEmpty {
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(found.indices, id: \.self) { index in
                    TextLink(found[index].words) { form.pick(tool: found[index].tool) }
                }
            }
        } else if !form.typed.isEmpty, !form.canTry {
            Phrase(SettingsRuleWords.noToolFound, .note)
        }
    }
}

/// "The stronger confirmation": when a press is not enough, and when it is.
private struct SetPermissionsStronger: View {
    let note: AppWords

    var body: some View {
        SettingsGroup(SetPermissionsWords.stronger, note: note) {
            SettingsRow(
                title: { Phrase(SetPermissionsWords.pressNotEnough, .itemTitle) },
                detail: { Phrase(SetPermissionsWords.pressNotEnoughDetail, .itemDetail) })
            SettingsRow(
                title: { Phrase(SetPermissionsWords.pressEnough, .itemTitle) },
                detail: { Phrase(SetPermissionsWords.pressEnoughDetail, .itemDetail) })
        }
    }
}

/// "Instructions": the owner's own words, and "Edit" with "Save".
private struct SetPermissionsInstructionsGroup: View {
    let instructions: SetPermissionsInstructions
    let presses: SetPermissionsPresses
    let context: ScreenContext
    @State private var editing = false
    @State private var typed = ""

    var body: some View {
        SettingsGroup(SetPermissionsWords.instructions) {
            SettingsRow(
                title: { Phrase(SetPermissionsWords.standing, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.related) {
                        Phrase(SetPermissionsWords.standingDetail, .itemDetail)
                        if editing {
                            TextEditor(text: $typed)
                                .textStyle(.body)
                                .frame(minHeight: 96)
                                .padding(Space.related)
                                .background(
                                    RoundedRectangle(cornerRadius: Radius.control)
                                        .strokeBorder(Palette.line2))
                        } else {
                            text
                        }
                    }
                },
                control: { control })
        }
        if case .disabled(let off) = instructions.edit {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.instructions {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }

    @ViewBuilder private var text: some View {
        switch instructions.text {
        case .shown(let words):
            MarkedTextView(words, role: .pairValue, outsideLabel: ShellWords.fromOutside)
        case .none: Phrase(SetPermissionsWords.noInstructions, .note)
        case .couldNotRead: Phrase(ReadWords.couldNotRead, .note)
        case .loading: EmptyView()
        }
    }

    @ViewBuilder private var control: some View {
        if instructions.edit.drawn, let draftHash = instructions.draftHash {
            if editing {
                ActButton(
                    SetPermissionsWords.save, kind: .ink, height: .small,
                    state: instructions.act.button
                ) {
                    Task { await save(draftHash) }
                }
                .disabled(!instructions.edit.sends)
            } else {
                Button {
                    typed = written
                    editing = true
                } label: {
                    IconWords(icon: .edit, words: SetPermissionsWords.edit)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!instructions.edit.sends)
            }
        }
    }

    /// The words as the read gave them, to edit.
    private var written: String {
        if case .loaded(let answer) = context.source.loader.state(
            Calls.instructionsGet, InstructionsGetParams())
        {
            return answer.text.text
        }
        return ""
    }

    private func save(_ draftHash: Hash) async {
        let loader = context.source.loader
        await presses.saveInstructions(typed, draftHash: draftHash) {
            guard
                case .loaded(let now) = loader.state(Calls.instructionsGet, InstructionsGetParams())
            else { return false }
            return now.draftHash == draftHash
        }
        if presses.instructions?.state == .done { editing = false }
    }
}
