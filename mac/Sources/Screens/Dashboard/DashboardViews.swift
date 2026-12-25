// The dashboard's view line.

import Core
import SwiftUI

/// The dashboard's view lines.
enum DashboardViews {
    /// Its view line.
    @MainActor static let lines = [
        ViewLine(route: .dashboard) { route, _, context in
            guard case .dashboard(let view) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(DashboardPage(view: view, context: context))
        }
    ]
}
