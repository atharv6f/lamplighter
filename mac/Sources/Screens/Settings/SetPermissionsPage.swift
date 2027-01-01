// The permissions page: what each kind of work may do, what always asks, which
// approvals need authentication, then the opened folders and what the owner
// always allows, each with "Remove", and their own other rules when they have any.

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
                settings: loader.state(Calls.settingsGet, SettingsGetParams()),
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
            if let authentication = state.authentication {
                SetPermissionsAuthenticationGroup(
                    state: authentication, presses: presses, context: context)
            }
            SetPermissionsFoldersGroup(folders: state.folders, presses: presses, context: context)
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
                    control: removing,
                    confirm: { await removing.pressConfirming() })
            }
        }
        .holdingRead(Calls.ruleList, RuleListParams(), in: loader)
        .holdingRead(Calls.diskFolderList, DiskFolderListParams(), in: loader)
        .holdingRead(Calls.settingsGet, SettingsGetParams(), in: loader)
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
                    SettingsShown(SettingsRuleWords.decision.shown(.ask), role: .settingValue)
                }
            }
        }
        Phrase(SetPermissionsWords.jobs, .note)
        if case .disabled(let off) = listed.set {
            Phrase(off.controlsOffWords, .note)
        }
        if let setting = presses.setting {
            SettingsActAfter(
                control: setting,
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

/// Which approvals macOS asks the owner to confirm, with their fingerprint or the
/// Mac's password.
private struct SetPermissionsAuthenticationGroup: View {
    let state: SetPermissionsAuthentication
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup {
            SettingsRow(
                SetPermissionsWords.authentication, detail: SetPermissionsWords.sensitiveActions
            ) {
                if state.set.drawn {
                    SettingsPicker(
                        shown: state.shown,
                        choices: pickerChoices(
                            Authentication.known, SetPermissionsWords.authenticationChoice),
                        chosen: state.chosen, spoken: AttributedString(spoken), pick: pick
                    )
                    .disabled(
                        !state.set.sends || presses.authentication?.state.isAtAnEnd != true)
                } else {
                    SettingsShown(state.shown, role: .settingValue)
                }
            }
        }
        if let control = presses.authentication {
            SettingsActAfter(
                control: control,
                confirm: { await control.pressConfirming() })
        }
    }

    private var spoken: String {
        guard case .words(let words) = state.shown else {
            return SetPermissionsWords.authentication.text
        }
        return SetPermissionsWords.authentication.text + ", " + words.text
    }

    private func pick(_ picked: Authentication) {
        guard picked != state.chosen else { return }
        let rev = state.rev
        let loader = context.source.loader
        Task {
            await presses.require(picked, shownRev: rev) {
                loader.state(Calls.settingsGet, SettingsGetParams()).answer?.rev == rev
            }
        }
    }
}

/// The opened folders. While there is none, there is no group.
private struct SetPermissionsFoldersGroup: View {
    let folders: SetPermissionsFolders
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        switch folders {
        case .notShown: EmptyView()
        case .couldNotRead:
            SettingsNotRead {
                Task {
                    await context.source.loader.tryAgain(
                        Calls.diskFolderList, DiskFolderListParams())
                }
            }
        case .listed(let listed, let may):
            if !listed.isEmpty {
                SettingsGroup(SetPermissionsWords.folders) {
                    ForEach(listed, id: \.path) { row($0, may: may) }
                }
            }
        }
        if let closing = presses.closing {
            SettingsActAfter(
                control: closing,
                confirm: { await closing.pressConfirming() })
        }
    }

    /// The pointer's help says the whole path, which tells two folders of one name
    /// apart.
    private func row(_ folder: SetPermissionsFolder, may: MaySend) -> some View {
        SettingsRow(
            title: {
                SettingsRecord(folder.name, role: .settingName)
                    .help(Text(RecordTextView.drawn(RecordText(folder.path))))
            },
            detail: { SettingsShown(folder.access, role: .note) },
            control: {
                if may.drawn {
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
            })
    }
}

/// What the owner always allows. While there is nothing, there is no group.
private struct SetPermissionsAllowedGroup: View {
    let state: SetPermissionsState
    let presses: SetPermissionsPresses
    let context: ScreenContext

    var body: some View {
        if case .listed(let listed) = state.rules, !listed.allowed.isEmpty {
            SettingsGroup(SetPermissionsWords.alwaysAllowed) {
                ForEach(listed.allowed, id: \.id) { rule in
                    SetPermissionsRuleRow(
                        rule: rule, listed: listed, presses: presses, context: context)
                }
            }
        }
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
