// The app "Lamplighter": the owner's own. It will build the adapters, hand
// them to the core and open the window. It is the only place, with the
// trial app, where an adapter is built.

import SwiftUI

/// The owner's app. For now an empty window.
@main
struct LamplighterApp: App {
    var body: some Scene {
        Window("Lamplighter", id: "main") {
            EmptyView()
        }
    }
}
