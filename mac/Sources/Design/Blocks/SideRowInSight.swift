// A side menu row the keyboard moves onto is scrolled into sight. With
// Keyboard navigation on, Tab moves onto every row of the chats, also one
// scrolled out of the window, and the Mac's ring round it would then be
// drawn where no one sees it. Each row says when it has the keyboard, and
// the menu scrolls to that row as it does for the open chat's row.

import SwiftUI

extension EnvironmentValues {
    /// The id of the side menu row this view lies in, if it lies in one.
    @Entry var sideMenuRow: AnyHashable?
}

/// The side menu row that has the keyboard, if one has.
struct SideRowWithTheKeyboard: PreferenceKey {
    static var defaultValue: AnyHashable? { nil }

    static func reduce(value: inout AnyHashable?, nextValue: () -> AnyHashable?) {
        value = value ?? nextValue()
    }
}

extension View {
    /// Makes this view a row of the side menu's chats, under `row`: the
    /// menu can scroll to it, for the open chat or for the keyboard.
    public func sideMenuRow<Row: Hashable>(_ row: Row) -> some View {
        background(alignment: .top) {
            // The place the menu scrolls to reaches below the row by the
            // fade's height, so a row scrolled up from below the foot stops
            // clear of the fade, its ring drawn whole.
            Color.clear.id(row).padding(.bottom, -sideMenuChatsFade)
        }
        .environment(\.sideMenuRow, AnyHashable(row))
    }
}
