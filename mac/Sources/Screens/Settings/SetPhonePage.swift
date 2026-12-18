// The phone page: whether a phone is paired through Telegram, "Pair" with
// the code the owner sends from the phone while a pairing is open, "Unpair",
// and the service's switch that copies what needs the owner to the phone.
// The page before a phone is paired is the canvas's own row with the app's
// words, since the canvas draws only the paired page.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The phone page.
struct SetPhonePage: View {
    let context: ScreenContext
    @State private var presses: SetPhonePresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsPhone) { _, _, context in
        AnyView(SetPhonePage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: SetPhonePresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let settings = loader.state(Calls.settingsGet, SettingsGetParams())
        let state = setPhoneState(
            SetPhoneInputs(
                state: context.state, phone: loader.state(Calls.phoneGet, PhoneGetParams()),
                settings: settings, facts: context.source.store.facts, now: context.now()),
            presses: presses)
        PlacePage(SetPhoneWords.title) {
            switch state.pairing {
            case .loading: EmptyView()
            case .couldNotRead:
                SettingsNotRead {
                    Task { await loader.tryAgain(Calls.phoneGet, PhoneGetParams()) }
                }
            case .paired, .notPaired, .open:
                SettingsGroup(note: SetPhoneWords.note) {
                    SettingsRow(
                        title: { Phrase(SetPhoneWords.telegram, .itemTitle) },
                        detail: { SetPhonePairingDetail(pairing: state.pairing) },
                        control: { pairControl(state) })
                    if let on = state.sendsNotices, case .loaded(let answer) = settings {
                        SettingsRow(
                            title: { Phrase(SetPhoneWords.sendNotices, .itemTitle) },
                            detail: { Phrase(SetPhoneWords.sendNoticesDetail, .itemDetail) },
                            control: { noticesSwitch(state, on: on, rev: answer.rev) })
                    }
                }
                if case .notPaired(tokenSet: false) = state.pairing,
                    context.opens(.settings(.secretAdd(name: nil)))
                {
                    TextLink(SetPhoneWords.addToken) {
                        context.navigation.open(
                            .settings(.secretAdd(name: SettingsSecret.telegram.rawValue)))
                    }
                }
                SetPhoneAfter(presses: presses, zone: context.zone)
            }
        }
        .holdingRead(Calls.phoneGet, PhoneGetParams(), in: loader)
        .onDisappear {
            presses.pair?.leave()
            presses.unpair?.leave()
            presses.notices?.leave()
        }
    }

    /// "Pair" before a phone is paired, "Unpair" once one is.
    @ViewBuilder private func pairControl(_ state: SetPhoneState) -> some View {
        if state.pair.may.drawn {
            ActButton(SetPhoneWords.pair, kind: .line, height: .small, state: state.pair.act.button)
            { Task { await presses.startPairing() } }
            .disabled(!state.pair.may.sends)
        } else if state.unpair.may.drawn {
            ActButton(
                SetPhoneWords.unpair, kind: .line, height: .small, state: state.unpair.act.button
            ) { Task { await presses.endPairing() } }
            .disabled(!state.unpair.may.sends)
        }
    }

    @ViewBuilder private func noticesSwitch(_ state: SetPhoneState, on: Bool, rev: Rev)
        -> some View
    {
        if state.noticesSwitch.drawn {
            let loader = context.source.loader
            Toggle(
                isOn: Binding(
                    get: { on },
                    set: { value in
                        Task {
                            await presses.sendNotices(value, shownRev: rev) {
                                guard
                                    case .loaded(let answer) = loader.state(
                                        Calls.settingsGet, SettingsGetParams())
                                else { return false }
                                return answer.rev == rev
                            }
                        }
                    })
            ) {
                Text(verbatim: SetPhoneWords.sendNotices.text)
            }
            .toggleStyle(.canvasSwitch)
            .labelsHidden()
            .disabled(!state.noticesSwitch.sends || state.noticesAct == .sending)
        }
    }
}

/// What the pairing's row says under its name: paired, not paired, or the
/// code to send and the time left.
private struct SetPhonePairingDetail: View {
    let pairing: SetPhonePairing

    var body: some View {
        switch pairing {
        case .paired: Phrase(SetPhoneWords.paired, .itemDetail)
        case .notPaired(let tokenSet):
            Phrase(tokenSet ? SetPhoneWords.notPaired : SetPhoneWords.noToken, .itemDetail)
        case .open(let code, let timeLeft):
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(SetPhoneWords.sendCode, .itemDetail)
                RecordTextView(code, role: .exact)
                Phrase(SetPhoneWords.endsIn + " " + timeLeft, .note)
            }
        case .loading, .couldNotRead: EmptyView()
        }
    }
}

/// Under the card: each act's challenge card and the lines after it.
private struct SetPhoneAfter: View {
    let presses: SetPhonePresses
    let zone: DrawingZone

    var body: some View {
        if let pair = presses.pair {
            SettingsActAfter(
                control: pair, zone: zone, confirm: { await presses.confirmPairing() },
                pressAgain: { await presses.startPairing() })
        }
        if let unpair = presses.unpair {
            SettingsActAfter(
                control: unpair, zone: zone, confirm: { await unpair.pressConfirming() },
                pressAgain: { await presses.endPairing() })
        }
        if let notices = presses.notices {
            SettingsActAfter(
                control: notices, zone: zone, confirm: { await notices.pressConfirming() })
        }
    }
}
