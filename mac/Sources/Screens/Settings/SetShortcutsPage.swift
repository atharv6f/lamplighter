// The keyboard shortcuts page: what each key does, and the key.

import Core
import Design
import SwiftUI
import Words

/// The keyboard shortcuts page.
struct SetShortcutsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .settingsShortcuts) { _, _, context in
        AnyView(SetShortcutsPage(context: context))
    }

    var body: some View {
        let rows = SetShortcuts.rows(
            openFromAnyApp: context.switches.value(of: .openFromAnyApp))
        PlacePage(
            SetShortcuts.title, width: .settings,
            back: { SettingsBack(page: .shortcuts, navigation: context.navigation) }
        ) {
            SettingsGroup {
                ForEach(rows.indices, id: \.self) { index in
                    let row = rows[index]
                    SettingsRow(row.does) {
                        Phrase(row.keys, .settingValue)
                            .accessibilityLabel(Text(verbatim: row.spoken.text))
                    }
                }
            }
        }
    }
}
