// The general page: this Mac's part of Lamplighter, the app's two switches,
// the time zone, the version, the way to what was deleted, and the two Mac
// steps behind their cards,
// "Check now" and "Uninstall". "Keep Lamplighter running" is drawn on and
// cannot be pressed: no step installs from this page.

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
                switches: context.switches, alerting: context.alerting, update: context.update))
    }

    var body: some View {
        let loader = context.source.loader
        let settings = loader.state(Calls.settingsGet, SettingsGetParams())
        let macZone = context.macZone()
        let state = setGeneralState(
            SetGeneralInputs(
                state: context.state, settings: settings, facts: context.source.store.facts,
                macZone: macZone.isEmpty ? nil : macZone, version: context.appVersion,
                working: context.source.store.status?.working ?? []),
            switches: context.switches, presses: presses)
        ScrollViewReader { page in
            PlacePage(SetGeneralWords.title) {
                SetGeneralThisMac(
                    state: state, presses: presses, context: context, macZone: macZone)
                SetGeneralLamplighter(state: state, presses: presses, context: context)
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
        .onDisappear {
            presses.zone?.leave()
            presses.stayAwake?.leave()
            // The update is the app's own and stays; its card goes with the page.
            presses.update.cancel()
        }
    }
}

/// "This Mac": running, staying awake, the menu bar, notifications and the time zone.
private struct SetGeneralThisMac: View {
    let state: SetGeneralState
    let presses: SetGeneralPresses
    let context: ScreenContext
    let macZone: String

    var body: some View {
        SettingsGroup(SetGeneralWords.thisMac) {
            SettingsRow(
                title: { Phrase(SetGeneralWords.keepRunning, .itemTitle) },
                detail: { Phrase(SetGeneralWords.keepRunningDetail, .itemDetail) },
                control: {
                    Toggle(isOn: .constant(state.keepsRunning)) {
                        Text(verbatim: SetGeneralWords.keepRunning.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    .labelsHidden()
                    .disabled(true)
                })
            if let stayAwake = state.stayAwake {
                SettingsRow(
                    title: { Phrase(SetGeneralWords.stayAwake, .itemTitle) },
                    detail: { Phrase(SetGeneralWords.stayAwakeDetail, .itemDetail) },
                    control: { stayAwakeSwitch(stayAwake) })
            }
            SettingsRow(
                title: { Phrase(SetGeneralWords.menuBar, .itemTitle) },
                detail: { Phrase(SetGeneralWords.menuBarDetail, .itemDetail) },
                control: {
                    Toggle(
                        isOn: Binding(
                            get: { state.showInMenuBar }, set: { presses.showInMenuBar($0) })
                    ) {
                        Text(verbatim: SetGeneralWords.menuBar.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    .labelsHidden()
                })
            SettingsRow(
                title: { Phrase(SetGeneralWords.notify, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.inControl) {
                        Phrase(SetGeneralWords.notifyDetail, .itemDetail)
                        if let note = state.notifyNote {
                            Phrase(note, .note)
                        }
                    }
                },
                control: {
                    Toggle(
                        isOn: Binding(
                            get: { state.notifyMe },
                            set: { on in Task { await presses.notifyMe(on) } })
                    ) {
                        Text(verbatim: SetGeneralWords.notify.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    .labelsHidden()
                })
            SettingsRow(
                title: { Phrase(SetGeneralWords.zone, .itemTitle) },
                control: { zone })
        }
        if case .disabled(let off) = state.zone.pick {
            Phrase(off.controlsOffWords, .note)
        }
        if let control = presses.stayAwake {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
        if let control = presses.zone {
            SettingsActAfter(
                control: control, zone: context.zone, confirm: { await control.pressConfirming() })
        }
    }

    /// The switch shows what the settings say, so a press that did not go
    /// through leaves it as it was.
    private func stayAwakeSwitch(_ shown: SetGeneralStayAwake) -> some View {
        Toggle(
            isOn: Binding(
                get: { shown.on },
                set: { on in
                    guard let rev = shownRev else { return }
                    Task { await presses.keepAwake(on, shownRev: rev) { shownRev == rev } }
                })
        ) {
            Text(verbatim: SetGeneralWords.stayAwake.text)
        }
        .toggleStyle(.canvasSwitch)
        .labelsHidden()
        .disabled(!shown.flip.sends || presses.stayAwake?.state.isAtAnEnd != true)
    }

    /// The mark of the settings as the page draws them now.
    private var shownRev: Rev? {
        guard
            case .loaded(let answer) = context.source.loader.state(
                Calls.settingsGet, SettingsGetParams())
        else { return nil }
        return answer.rev
    }

    /// The zone as it stands, and "Same as this Mac" to pick when it is not.
    @ViewBuilder private var zone: some View {
        switch state.zone.shown {
        case .sameAsThisMac: Phrase(SetGeneralWords.sameAsThisMac, .said)
        case .named(let name):
            HStack(spacing: Space.blocks) {
                RecordTextView(name, role: .said)
                pickControl
            }
        case .notSet:
            HStack(spacing: Space.blocks) {
                Phrase(SetGeneralWords.zoneNotSet, .said)
                pickControl
            }
        case .couldNotRead: Phrase(ReadWords.couldNotRead, .said)
        case .loading: EmptyView()
        }
    }

    @ViewBuilder private var pickControl: some View {
        if state.zone.pick.drawn,
            case .loaded(let answer) = context.source.loader.state(
                Calls.settingsGet, SettingsGetParams())
        {
            let loader = context.source.loader
            let rev = answer.rev
            ActButton(
                SetGeneralWords.sameAsThisMac, kind: .line, height: .small,
                state: state.zone.act.button
            ) {
                Task {
                    await presses.pickZone(macZone, shownRev: rev) {
                        guard
                            case .loaded(let now) = loader.state(
                                Calls.settingsGet, SettingsGetParams())
                        else { return false }
                        return now.rev == rev
                    }
                }
            }
            .disabled(!state.zone.pick.sends)
        }
    }
}

/// "Lamplighter": the version with "Check now", updates by itself, the
/// set-up again, and "Uninstall".
private struct SetGeneralLamplighter: View {
    let state: SetGeneralState
    let presses: SetGeneralPresses
    let context: ScreenContext

    var body: some View {
        SettingsGroup(SetGeneralWords.lamplighter) {
            SettingsRow(
                title: { Phrase(SetGeneralWords.appVersion, .itemTitle) },
                detail: {
                    VStack(alignment: .leading, spacing: Space.related) {
                        HStack(spacing: 0) {
                            RecordTextView(state.version, role: .itemDetail)
                            Phrase(SetGeneralWords.builtHere, .itemDetail)
                        }
                        if let waits = state.updateWaits {
                            Phrase(waits, .itemDetail)
                        }
                    }
                },
                control: {
                    if case .drawn(let stage) = state.update {
                        SettingsStepButton(
                            words: SetGeneralWords.checkNow, kind: .line, stage: stage,
                            ask: { presses.update.ask() }
                        )
                        .disabled(state.updateWaits != nil)
                    }
                })
            SettingsRow(
                title: { Phrase(SetGeneralWords.checksByItself, .itemTitle) },
                detail: { Phrase(SetGeneralWords.checksByItselfDetail, .itemDetail) },
                control: {
                    // There is no update feed to ask, so the switch is
                    // drawn off and cannot be pressed.
                    Toggle(isOn: .constant(false)) {
                        Text(verbatim: SetGeneralWords.checksByItself.text)
                    }
                    .toggleStyle(.canvasSwitch)
                    .labelsHidden()
                    .disabled(true)
                })
            if context.opens(.settings(.deleted)) {
                SetGeneralDeleted(context: context)
            }
            SettingsRow(
                title: { Phrase(SetGeneralWords.uninstall, .itemTitle) },
                detail: { Phrase(SetGeneralWords.uninstallDetail, .itemDetail) },
                control: {
                    if case .drawn(let stage) = state.uninstall {
                        SettingsStepButton(
                            words: SetGeneralWords.uninstall, kind: .remove, stage: stage,
                            ask: { presses.uninstall.ask() })
                    }
                })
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
        if case .drawn(let stage) = state.uninstall {
            SettingsStepAfter(
                stage: stage,
                words: SettingsStepWords(
                    card: SetGeneralWords.uninstallCard, confirm: SetGeneralWords.uninstall,
                    running: SetGeneralWords.uninstalling, done: SetGeneralWords.uninstalled),
                confirm: { await presses.uninstall.confirm() },
                cancel: { presses.uninstall.cancel() }
            )
            .id(SetGeneralCard.uninstall)
        }
    }
}

/// "Deleted things", with how many there are, which opens their page.
private struct SetGeneralDeleted: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        SettingsLinkRow(
            title: { Phrase(DeletedWords.row, .itemTitle) },
            control: {
                if case .loaded(let answer) = loader.state(
                    Calls.deletedList, DeletedListParams())
                {
                    Phrase(countWords(answer.things.count), .itemDetail)
                }
            },
            action: { context.navigation.open(.settings(.deleted)) }
        )
        .holdingRead(Calls.deletedList, DeletedListParams(), in: loader)
    }
}

/// The page's two step cards, as places to scroll to.
private enum SetGeneralCard: Hashable {
    case update, uninstall
}
