// The app "Lamplighter Trial": the one that holds made-up data. It will link
// to a trial copy, the scripted link or a fixture, and never to the owner's
// own service.

import SwiftUI

/// The trial app. For now an empty window.
@main
struct TrialApp: App {
    var body: some Scene {
        Window("Lamplighter Trial", id: "main") {
            EmptyView()
        }
    }
}
