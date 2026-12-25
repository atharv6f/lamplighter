// A side menu row the keyboard moves onto is scrolled into sight. With
// Keyboard navigation on, Tab moves onto every row of the chats, also one
// scrolled out of the window, and the Mac's ring round it would then be
// drawn where no one sees it. Each control in a row says when it has the
// keyboard, and the menu scrolls to that row as it does for the open
// chat's row.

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
            // clear of the fade, and a little above it, since the Mac draws
            // its ring a few points outside the row. Either way the ring is
            // drawn whole.
            Color.clear.id(row).padding(.top, -Space.related).padding(
                .bottom, -sideMenuChatsFade)
        }
        .environment(\.sideMenuRow, AnyHashable(row))
    }

    /// Tells the side menu when this control has the keyboard, if it lies in
    /// one of the menu's rows, so the menu scrolls that row into sight.
    func tellsTheSideMenuOfTheKeyboard() -> some View {
        modifier(TellsTheSideMenuOfTheKeyboard())
    }
}

private struct TellsTheSideMenuOfTheKeyboard: ViewModifier {
    @Environment(\.sideMenuRow) private var row
    // The focus value a button style reads stays false on the Mac when Tab
    // moves onto the button, so the control keeps its own focus state.
    @FocusState private var hasTheKeyboard: Bool

    func body(content: Content) -> some View {
        content
            .focused($hasTheKeyboard)
            .preference(key: SideRowWithTheKeyboard.self, value: hasTheKeyboard ? row : nil)
    }
}
