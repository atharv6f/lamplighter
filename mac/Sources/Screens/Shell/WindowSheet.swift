// A page's sheet, drawn by the window: the page that opens a sheet is only a
// part of the window, and the sheet covers all of it.

import SwiftUI

/// The sheet a page has open, on its way up to the window.
struct WindowSheet {
    let view: AnyView
}

/// Carries the open sheet from the page to the window.
struct WindowSheetKey: PreferenceKey {
    static var defaultValue: WindowSheet? { nil }

    static func reduce(value: inout WindowSheet?, nextValue: () -> WindowSheet?) {
        // One page is open at a time, and it opens one sheet at a time.
        value = value ?? nextValue()
    }
}

extension EnvironmentValues {
    /// Whether a sheet covers the window's page.
    @Entry var isUnderASheet = false
}

extension View {
    /// Draws a sheet over the whole window while there is an `item` for it.
    func windowSheet<Item, Sheet: View>(
        _ item: Item?, @ViewBuilder sheet: (Item) -> Sheet
    ) -> some View {
        // A preference set here would take the place of one set inside, also
        // with no item, so a page could have only one sheet.
        let open = item.map { WindowSheet(view: AnyView(sheet($0))) }
        return transformPreference(WindowSheetKey.self) { shown in
            if let open { shown = open }
        }
    }
}
