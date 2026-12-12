// What the menu bar's panel shows: the menu bar's route, drawn through the
// gate from the main source, whatever the window shows. The panel has a place
// of its own, and a press there that opens another route opens the main
// window at that route and closes the panel: nothing but the panel's own
// route is drawn in it.

import Core
import SwiftUI

/// The panel's content.
struct MenuBarPanel: View {
    let app: OwnersApp
    /// Brings the main window to the front, opening it if it is closed.
    let openWindow: @MainActor () -> Void
    /// Closes the panel.
    let close: @MainActor () -> Void
    /// The panel's own place, always back at the panel's route.
    @State private var navigation = Navigation(top: .menuBar)

    var body: some View {
        let frame = app.panelFrame(navigation: navigation)
        let context = ScreenContext(
            frame: frame, lines: ShellLines.routes, built: Set(ShellLines.views.map(\.route)),
            partViews: ShellLines.partViews)
        Router(
            context: context, lines: ShellLines.routes, views: ShellLines.views,
            built: Set(ShellLines.views.map(\.route))
        )
        .deadLinks()
        .onChange(of: navigation.current) { _, route in
            guard route != .menuBar else { return }
            navigation.openTop(.menuBar)
            app.navigation.openTop(route)
            close()
            openWindow()
        }
    }
}
