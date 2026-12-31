// The settings' frame: while a settings page is shown, the settings' own
// side menu stands where the main one does, with "Back" out of the
// settings at its top. A page reached from another settings page places
// the frame's "Back" link to that page over its title.

import Core
import Design
import SwiftUI

/// The settings' side menu, drawn from its state.
struct SettingsSideMenu: View {
    let state: SettingsMenuState
    let navigation: Navigation

    var body: some View {
        SettingsMenu {
            // Out of the settings, to the page they were opened over.
            SideItem(SettingsFrameWords.back, icon: .back, isHere: false) {
                navigation.leaveSettings()
                SettingsWindow.of(navigation).left()
            }
        } pages: {
            ForEach(state.entries, id: \.self) { entry in
                SideItem(entry.words, icon: entry.icon, isHere: state.here == entry) {
                    navigation.openTop(.settings(entry.page))
                }
                .disabled(state.closed.contains(entry))
            }
        }
    }
}

extension SettingsEntry {
    /// The entry's icon in the menu.
    fileprivate var icon: Icon {
        switch self {
        case .general: .sliders
        case .models: .model
        case .permissions: .hand
        case .notifications: .bell
        case .usage: .chart
        case .privacy: .shield
        case .developer: .code
        }
    }
}

/// The "Back" link a settings page reached from another one places over its
/// title. On an entry's own page it draws nothing.
struct SettingsBack: View {
    let page: SettingsPage
    let navigation: Navigation

    var body: some View {
        if let from = page.reachedFrom {
            BackLink(from.words) {
                // The page it came from, or that page anew when this one was
                // opened some other way.
                if navigation.canGoBack {
                    navigation.back()
                } else {
                    navigation.openTop(.settings(from.page))
                }
            }
        }
    }
}
