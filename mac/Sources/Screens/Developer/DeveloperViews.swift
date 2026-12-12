// The developer's place area's view lines: the view of each of its route
// lines, and of each of its part lines.

import Core
import SwiftUI

/// The developer's place area's view lines.
enum DeveloperViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        ViewLine(route: .recordCompare) { route, _, context in
            guard case .recordCompare(let first, let second) = route else {
                return AnyView(NeedsNewerPage())
            }
            return AnyView(RecordComparePage(first: first, second: second, context: context))
        },
        ViewLine(route: .safetyRecord) { _, _, context in
            AnyView(SafetyRecordPage(context: context))
        },
        ViewLine(route: .machinery) { _, _, context in
            AnyView(SetMachineryPage(context: context))
        },
        ViewLine(route: .words) { _, _, context in AnyView(WordsPage(context: context)) },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
