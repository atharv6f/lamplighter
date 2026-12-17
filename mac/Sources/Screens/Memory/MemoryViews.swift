// The memory area's view lines: the view of each of its route lines, and of
// each of its part lines.

import Core
import SwiftUI

/// The memory area's view lines.
enum MemoryViews {
    /// Its view lines.
    @MainActor static let lines = [
        ViewLine(route: .memory) { _, _, context in
            AnyView(MemoryScreen(context: context))
        },
        ViewLine(route: .memoryFact) { route, _, context in
            guard case .memoryFact(let fact) = route else { return AnyView(NeedsNewerPage()) }
            // A new identity for each fact, so the page's own state starts
            // again when one fact's page opens another's.
            return AnyView(MemoryFactScreen(fact: fact, context: context).id(fact))
        },
        ViewLine(route: .memoryTest) { _, _, context in
            AnyView(MemoryTestScreen(context: context))
        },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
