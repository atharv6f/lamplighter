// The general page: opening at login, the lamp in the menu bar, staying awake,
// the key that opens the app from any other, the version with its update, and
// the ways to what was deleted, the shortcuts and the instructions. The two
// Mac steps, the update and uninstalling, run behind their cards.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The general page.
struct SetGeneralPage: View {
    let context: ScreenContext
    @State private var presses: SetGeneralPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsGeneral) { _, _, context in
        AnyView(SetGeneralPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(
            initialValue: SetGeneralPresses(
                acts: context.acts, steps: context.steps, source: context.stepSource,
                switches: context.switches, loginItem: context.services.loginItem,
                update: context.update))
    }

    var body: some View {
        let loader = context.source.loader
        let macZone = context.macZone()
        let state = setGeneralState(
            SetGeneralInputs(
                state: context.state,
                settings: loader.state(Calls.settingsGet, SettingsGetParams()),
                facts: context.source.store.facts, macZone: macZone.isEmpty ? nil : macZone,
                version: context.appVersion, working: context.source.store.status?.working ?? []),
            switches: context.switches, presses: presses, updates: context.services.updates,
            uninstalling: context.services.uninstalling)
        ScrollViewReader { page in
            PlacePage(SetGeneralWords.title, width: .settings) {
                SetGeneralThisMac(
                    state: state, presses: presses, context: context, macZone: macZone)
                SetGeneralVersion(state: state, presses: presses, context: context)
                SetGeneralMore(state: state, presses: presses, context: context)
            }
            // A step's card is drawn under the group, which can be below the
            // window's bottom: a first press that showed nothing in view
            // looked like a press that did nothing.
            .onChange(of: state.update.isAsking) { _, asking in
                if asking {
                    withAnimation { page.scrollTo(SetGeneralCard.update, anchor: .bottom) }
                }
            }
            .onChange(of: state.uninstall.isAsking) { _, asking in
                if asking {
                    withAnimation { page.scrollTo(SetGeneralCard.uninstall, anchor: .bottom) }
                }
            }
        }
        .reopens(onNewAppOf: state.update, context)
        .task { await presses.readLoginItem() }
        // The owner comes back from System Settings, where they may have
        // allowed it.
        .onReceive(
            NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)
        ) { _ in Task { await presses.readLoginItem() } }
        .onDisappear {
            presses.zone?.leave()
            presses.stayAwake?.leave()
            // The update is the app's own and stays; its card goes with the page.
            presses.update.cancel()
            context.services.uninstalling?.cancel()
        }
    }
}

/// How the app and this Mac go together.
private struct SetGeneralThisMac: View {
    let state: SetGeneralState
    let presses: SetGeneralPresses
    let context: ScreenContext
    let macZone: String

    var body: some View {
        SettingsGroup {
            if let login = state.opensAtLogin {
                SettingsSwitchRow(
                    name: SetGeneralWords.openAtLogin,
                    detail: login == .waitsForSystemSettings ? SetGeneralWords.allowLogin : nil,
                    isOn: login != .off
                ) { on in Task { await presses.openAtLogin(on) } }
            }
            SettingsSwitchRow(name: SetGeneralWords.menuBar, isOn: state.showInMenuBar) {
                presses.showInMenuBar($0)
            }
            if let stayAwake = state.stayAwake {
                SettingsSwitchRow(
                    name: SetGeneralWords.stayAwake, detail: SetGeneralWords.stayAwakeDetail,
                    isOn: stayAwake.on
                ) { on in keepAwake(on) }
                .disabled(!stayAwake.flip.sends || presses.stayAwake?.state.isAtAnEnd != true)
            }
            SettingsRow(SetGeneralWords.openFromAnyApp) {
                SettingsPicker(
                    shown: .words(
                        state.openFromAnyApp ? SetGeneralWords.optionSpace : SetGeneralWords.noKey),
                    choices: [
                        (value: true, words: SetGeneralWords.optionSpace),
                        (value: false, words: SetGeneralWords.noKey),
                    ],
                    chosen: state.openFromAnyApp
                ) { presses.openFromAnyApp($0) }
            }
            if let zone = state.zone {
                SettingsRow(SetGeneralWords.zone) { zoneChoice(zone) }
            }
        }
        if case .disabled(let off)? = state.stayAwake?.flip {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.stayAwake {
            SettingsActAfter(
                control: control, confirm: { await control.pressConfirming() })
        }
        if let control = presses.zone {
            SettingsActAfter(
                control: control, confirm: { await control.pressConfirming() })
        }
    }

    /// The switch shows what the settings say, so a press that did not go
    /// through leaves it as it was.
    private func keepAwake(_ on: Bool) {
        guard let rev = shownRev else { return }
        Task { await presses.keepAwake(on, shownRev: rev) { shownRev == rev } }
    }

    /// The mark of the settings as the page draws them now.
    private var shownRev: Rev? {
        context.source.loader.state(Calls.settingsGet, SettingsGetParams()).answer?.rev
    }

    /// The zone the times are in, with this Mac's to pick in its place.
    @ViewBuilder private func zoneChoice(_ zone: SetGeneralZone) -> some View {
        switch zone.shown {
        case .couldNotRead: Phrase(ReadWords.couldNotRead, .settingValue)
        case .notSet: zoneChoice(.words(SetGeneralWords.zoneNotSet), pick: zone.pick)
        case .named(let name): zoneChoice(.notKnown(name), pick: zone.pick)
        }
    }

    @ViewBuilder private func zoneChoice(_ shown: ShownValue, pick: MaySend) -> some View {
        if pick.drawn {
            SettingsPicker(
                shown: shown, choices: [(value: true, words: SetGeneralWords.sameAsThisMac)],
                chosen: nil
            ) { _ in
                guard let rev = shownRev else { return }
                Task { await presses.pickZone(macZone, shownRev: rev) { shownRev == rev } }
            }
            .disabled(!pick.sends || presses.zone?.state.isAtAnEnd != true)
        } else {
            SettingsShown(shown, role: .settingValue)
        }
    }
}

/// The version, and "Check now", which updates Lamplighter.
private struct SetGeneralVersion: View {
    let state: SetGeneralState
    let presses: SetGeneralPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup {
            SettingsRow(
                title: {
                    HStack(spacing: Space.inControl) {
                        Phrase(SetGeneralWords.version, .settingName)
                        SettingsRecord(state.version, role: .settingName)
                    }
                },
                detail: { if let detail { Phrase(detail, .note) } },
                control: {
                    if let press = state.newVersion?.press { newVersionButton(press) }
                    if case .drawn(let stage) = state.update {
                        Button(SetGeneralWords.checkNow.text) { presses.update.ask() }
                            .buttonStyle(.settingWord)
                            .disabled(
                                state.updateWaits != nil || stage == .asking || stage == .running)
                    }
                })
            if let byItself = state.newVersion?.byItself {
                SettingsSwitchRow(
                    name: SetGeneralWords.updatesByItself,
                    detail: SetGeneralWords.updatesByItselfDetail, isOn: byItself
                ) { context.switches.set(.updatesByItself, to: $0) }
            }
        }
        if case .drawn(let stage) = state.update {
            SettingsStepAfter(
                stage: stage,
                words: .update(stage),
                confirm: { await presses.update.confirm() }, cancel: { presses.update.cancel() },
                confirmShut: state.updateWaits != nil
            )
            .id(SetGeneralCard.update)
            if state.update.newAppIsIn {
                UpdateReopen(context: context)
            }
        }
    }
}

extension SetGeneralVersion {
    private var detail: AppWords? {
        if let newVersion = state.newVersion { return newVersion.says }
        return state.update == .leftOut ? nil : state.updateWaits
    }

    @ViewBuilder private func newVersionButton(_ press: SetGeneralNewVersion.Press) -> some View {
        let updates = context.services.updates
        switch press {
        case .look:
            Button(SetGeneralWords.checkNow.text) { Task { await updates?.look() } }
                .buttonStyle(.settingWord)
        case .install:
            Button(SetGeneralWords.updateNow.text) { Task { await updates?.installNow() } }
                .buttonStyle(.settingWord)
                .disabled(state.updateWaits != nil)
        }
    }
}

/// The ways to the pages under this one, and uninstalling.
private struct SetGeneralMore: View {
    let state: SetGeneralState
    let presses: SetGeneralPresses
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        SettingsGroup {
            if context.opens(.settings(.deleted)) {
                SettingsLinkRow(DeletedWords.row, value: howManyDeleted) {
                    context.navigation.open(.settings(.deleted))
                }
                .holdingRead(Calls.deletedList, DeletedListParams(), in: loader)
            }
            SettingsLinkRow(SetShortcuts.title) {
                context.navigation.open(.settings(.shortcuts))
            }
            if context.opens(.settings(.instructions)) {
                SettingsLinkRow(SetInstructionsWords.title) {
                    context.navigation.open(.settings(.instructions))
                }
            }
            if case .drawn(let stage) = state.uninstall {
                SettingsLinkRow(SetGeneralWords.uninstallRow) {
                    if let uninstalling { uninstalling.ask() } else { presses.uninstall.ask() }
                }
                .disabled(stage == .asking || stage == .running)
            }
        }
        if case .drawn(let stage) = state.uninstall {
            uninstallCard(stage).id(SetGeneralCard.uninstall)
        }
    }

    private var uninstalling: Uninstalling? { context.services.uninstalling }

    @ViewBuilder private func uninstallCard(_ stage: SettingsStepStage) -> some View {
        if let uninstalling {
            let everything = uninstalling.deletesEverything
            SettingsStepAfter(
                stage: stage,
                words: SettingsStepWords(
                    card: everything ? UninstallWords.cardForEverything : UninstallWords.card,
                    confirm: everything
                        ? UninstallWords.confirmEverything : SetGeneralWords.uninstall,
                    running: SetGeneralWords.uninstalling, done: SetGeneralWords.uninstalled),
                confirm: { await uninstalling.confirm() }, cancel: { uninstalling.cancel() },
                tick: SettingsTick(
                    words: UninstallWords.everything,
                    isOn: Binding(
                        get: { uninstalling.deletesEverything },
                        set: { uninstalling.deletesEverything = $0 })))
        } else {
            SettingsStepAfter(
                stage: stage,
                words: SettingsStepWords(
                    card: SetGeneralWords.uninstallCard, confirm: SetGeneralWords.uninstall,
                    running: SetGeneralWords.uninstalling, done: SetGeneralWords.uninstalled),
                confirm: { await presses.uninstall.confirm() },
                cancel: { presses.uninstall.cancel() })
        }
    }

    private var howManyDeleted: AppWords? {
        context.source.loader.state(Calls.deletedList, DeletedListParams()).answer.map {
            countWords($0.things.count)
        }
    }
}

/// The page's two step cards, as places to scroll to.
private enum SetGeneralCard: Hashable {
    case update, uninstall
}
