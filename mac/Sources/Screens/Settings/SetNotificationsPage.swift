// The notifications page: what the owner is told of, and whether this Mac
// shows it.

import Core
import Design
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
                switches: context.switches, alerting: context.alerting))
    }

    var body: some View {
        let state = setNotificationsState(switches: context.switches, presses: presses)
        PlacePage(SetNotificationsWords.title, width: .settings) {
            SettingsGroup(SetNotificationsWords.tellMeWhen) {
                ForEach(state.tellMeWhen, id: \.setting) { row in
                    SettingsSwitchRow(name: row.words, isOn: row.on) { on in
                        presses.tell(row.setting, on)
                    }
                }
            }
            SettingsGroup(SetNotificationsWords.place) {
                SettingsSwitchRow(
                    name: SetNotificationsWords.thisMac, detail: state.note, isOn: state.thisMac
                ) { on in
                    Task { await presses.thisMac(on) }
                }
            }
        }
    }
}
