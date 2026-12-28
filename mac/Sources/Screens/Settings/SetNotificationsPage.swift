// The notifications page: what the owner is told of, and whether this Mac
// shows it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The notifications page.
struct SetNotificationsPage: View {
    let context: ScreenContext
    @State private var presses: SetNotificationsPresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsNotifications) { _, _, context in
        AnyView(SetNotificationsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(
            initialValue: SetNotificationsPresses(
                acts: context.acts, alerting: context.alerting))
    }

    var body: some View {
        let state = setNotificationsState(
            settings: settings?.settings,
            flip: context.state.maySend(
                Calls.settingsSet.row, offered: context.source.store.facts),
            switches: context.switches, presses: presses)
        PlacePage(SetNotificationsWords.title, width: .settings) {
            if !state.tellMeWhen.isEmpty {
                SettingsGroup(SetNotificationsWords.tellMeWhen) {
                    ForEach(state.tellMeWhen, id: \.kind) { row in
                        SettingsSwitchRow(name: row.words, isOn: row.on) { on in
                            tell(row.kind, on)
                        }
                    }
                    .disabled(!state.flip.sends || presses.telling?.state.isAtAnEnd != true)
                }
            }
            if case .disabled(let off) = state.flip {
                Phrase(off.controlsOffWords, .note)
            }
            if let control = presses.telling {
                SettingsActAfter(
                    control: control, zone: context.zone,
                    confirm: { await control.pressConfirming() })
            }
            SettingsGroup(SetNotificationsWords.place) {
                SettingsSwitchRow(
                    name: SetNotificationsWords.thisMac, detail: state.note, isOn: state.thisMac
                ) { on in
                    Task { await presses.thisMac(on) }
                }
            }
        }
        .onDisappear { presses.telling?.leave() }
    }

    /// The settings as the app holds them.
    private var settings: SettingsGetReturns? {
        context.source.loader.state(Calls.settingsGet, SettingsGetParams()).answer
    }

    /// The switch shows what the settings say, so a press that did not go
    /// through leaves it as it was.
    private func tell(_ kind: AlertKind, _ on: Bool) {
        guard let rev = settings?.rev else { return }
        Task { await presses.tell(kind, on, shownRev: rev) { settings?.rev == rev } }
    }
}
