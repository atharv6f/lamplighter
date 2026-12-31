// The permissions page: what each kind of work may do, what always asks, then
// what the owner allowed for good, a command or an opened folder, each with
// "Remove", and their own other rules when they have any.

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
        _presses = State(initialValue: SetPermissionsPresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let state = setPermissionsState(
            SetPermissionsInputs(
                state: context.state, rules: loader.state(Calls.ruleList, RuleListParams()),
                folders: loader.state(Calls.diskFolderList, DiskFolderListParams()),
                facts: context.source.store.facts))
        PlacePage(SetPermissionsWords.title, width: .settings) {
            switch state.rules {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.ruleList, RuleListParams()) }
                }
            case .listed(let listed):
                SetPermissionsWorkGroup(listed: listed, presses: presses, context: context)
            }
            SetPermissionsAllowedGroup(state: state, presses: presses, context: context)
            if case .listed(let listed) = state.rules, !listed.others.isEmpty {
                SettingsGroup(SetPermissionsWords.yourRules) {
                    ForEach(listed.others, id: \.id) { rule in
                        SetPermissionsRuleRow(
                            rule: rule, listed: listed, presses: presses, context: context)
                    }
                }
            }
            if let removing = presses.removing {
                SettingsActAfter(
                    control: removing, zone: context.zone,
                    confirm: { await removing.pressConfirming() })
            }
        }
        .holdingRead(Calls.ruleList, RuleListParams(), in: loader)
        .holdingRead(Calls.diskFolderList, DiskFolderListParams(), in: loader)
        .onDisappear { presses.leave() }
    }
}

/// What each kind of work may do, then what always asks.
private struct SetPermissionsWorkGroup: View {
    let listed: SetPermissionsListed
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup {
            ForEach(listed.work, id: \.kind) { work in
                SettingsRow(work.name) { choice(work) }
            }
            ForEach(SetPermissionsWords.alwaysAsks, id: \.self) { name in
                SettingsRow(name) {
                    HStack(spacing: Space.related) {
                        IconView(.touchID, size: .size16).foregroundStyle(Palette.ink3)
                        SettingsShown(SettingsRuleWords.decision.shown(.ask), role: .settingValue)
                    }
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(Text(verbatim: SetPermissionsWords.askWithTouch.text))
                }
            }
        }
        Phrase(SetPermissionsWords.jobs, .note)
        if case .disabled(let off) = listed.set {
            Phrase(off.controlsOffWords, .note)
        }
        if let setting = presses.setting {
            SettingsActAfter(
                control: setting, zone: context.zone,
                confirm: { await setting.pressConfirming() })
        }
    }

    @ViewBuilder private func choice(_ work: SetPermissionsWork) -> some View {
        if listed.set.drawn {
            SettingsPicker(
                shown: work.shown,
                choices: pickerChoices(SettingsRuleWords.decisions, SettingsRuleWords.decision),
                chosen: work.decision, spoken: AttributedString(spoken(work))
            ) { picked in
                guard picked != work.decision else { return }
                let draftHash = listed.draftHash
                Task {
                    await presses.decide(
                        picked, for: work.kind, draftHash: draftHash,
                        stillAsShown: rulesStillHave(draftHash, in: context))
                }
            }
            .disabled(!listed.set.sends || presses.isChangingRules)
        } else {
            SettingsShown(work.shown, role: .settingValue)
        }
    }

    /// The choice with its row's name, since a page of choices that all read
    /// "Allow" says nothing to someone who hears it.
    private func spoken(_ work: SetPermissionsWork) -> String {
        guard case .words(let words) = work.shown else { return work.name.text }
        return work.name.text + ", " + words.text
    }
}

/// "Always allowed": the opened folders, then the rules that let something
/// through. While there is nothing, there is no group.
private struct SetPermissionsAllowedGroup: View {
    let state: SetPermissionsState
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        if !folders.isEmpty || !allowed.isEmpty {
            SettingsGroup(SetPermissionsWords.alwaysAllowed) {
                ForEach(folders, id: \.path) { folder in
                    SettingsRow(
                        title: { SetPermissionsFolderName(folder: folder) },
                        control: { close(folder) })
                }
                if case .listed(let listed) = state.rules {
                    ForEach(allowed, id: \.id) { rule in
                        SetPermissionsRuleRow(
                            rule: rule, listed: listed, presses: presses, context: context)
                    }
                }
            }
        }
        if state.folders == .couldNotRead {
            SettingsNotRead {
                Task {
                    await context.source.loader.tryAgain(
                        Calls.diskFolderList, DiskFolderListParams())
                }
            }
        }
        if let closing = presses.closing {
            SettingsActAfter(
                control: closing, zone: context.zone,
                confirm: { await closing.pressConfirming() })
        }
    }

    private var folders: [SetPermissionsFolder] {
        if case .listed(let folders, _) = state.folders { return folders }
        return []
    }

    private var allowed: [SetPermissionsRule] {
        if case .listed(let listed) = state.rules { return listed.allowed }
        return []
    }

    @ViewBuilder private func close(_ folder: SetPermissionsFolder) -> some View {
        if case .listed(_, let may) = state.folders, may.drawn {
            Button(SetPermissionsWords.remove.text) {
                Task { await presses.closeFolder(folder.path) }
            }
            .buttonStyle(.settingWord)
            .accessibilityLabel(
                Text(
                    AttributedString(SetPermissionsWords.remove.text + " ")
                        + RecordTextView.drawn(folder.name))
            )
            .disabled(!may.sends || presses.closing?.state.isAtAnEnd != true)
        }
    }
}

/// "The folder House papers, read only". The pointer's help says the whole
/// path, which tells two folders of one name apart.
private struct SetPermissionsFolderName: View {
    let folder: SetPermissionsFolder

    var body: some View {
        FlowRow(spacing: Space.inControl) {
            Phrase(SetPermissionsWords.folder, .settingName)
            HStack(spacing: 0) {
                SettingsRecord(folder.name, role: .settingName)
                Phrase(",", .settingName)
            }
            SettingsShown(folder.access, role: .settingName)
        }
        .accessibilityElement(children: .combine)
        .help(Text(RecordTextView.drawn(RecordText(folder.path))))
    }
}

/// One of the owner's rules: what it is for, what it decides when that isn't
/// "Allow", and its removal.
private struct SetPermissionsRuleRow: View {
    let rule: SetPermissionsRule
    let listed: SetPermissionsListed
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        SettingsRow(
            title: { what.accessibilityElement(children: .combine) },
            control: {
                HStack(spacing: Space.cards) {
                    if rule.decision != SettingsRuleWords.decision.shown(.allow) {
                        SettingsShown(rule.decision, role: .settingValue)
                    }
                    if listed.remove.drawn { remove }
                }
            })
    }

    private var remove: some View {
        Button(SetPermissionsWords.remove.text) {
            let draftHash = listed.draftHash
            Task {
                await presses.removeRule(
                    rule.id, draftHash: draftHash,
                    stillAsShown: rulesStillHave(draftHash, in: context))
            }
        }
        .buttonStyle(.settingWord)
        .disabled(!listed.remove.sends || presses.isChangingRules)
    }

    @ViewBuilder private var what: some View {
        switch rule.shown {
        case .command(let words):
            FlowRow(spacing: Space.inControl) {
                Phrase(SettingsRuleWords.command, .settingName)
                SettingsRecord(words, role: .settingName)
            }
        case .tool(let name):
            FlowRow(spacing: Space.inControl) {
                Phrase(SettingsRuleWords.tool, .settingName)
                PlainNameView(name, role: .settingName)
            }
        case .kind(let kind): SettingsShown(kind, role: .settingName)
        }
    }
}

/// Whether the rules still have the draft the page drew.
@MainActor private func rulesStillHave(_ draftHash: Hash, in context: ScreenContext)
    -> @MainActor () -> Bool
{
    let loader = context.source.loader
    return {
        loader.state(Calls.ruleList, RuleListParams()).answer?.draftHash == draftHash
    }
}
