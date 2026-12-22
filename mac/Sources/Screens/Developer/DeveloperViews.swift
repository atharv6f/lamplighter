// The developer's place area's view lines: the view of each of its route
// lines, and of each of its part lines.

import Core
import SwiftUI

/// The developer's place area's view lines.
enum DeveloperViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        ViewLine(route: .developer) { route, _, context in
            AnyView(DeveloperPage(context: context, atTrial: route == .developerTrial))
        },
        ViewLine(route: .recordSent) { route, _, context in
            guard case .recordSent(let run) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(RecordSentPage(run: run, context: context))
        },
        ViewLine(route: .recordCompare) { route, _, context in
            guard case .recordCompare(let first, let second) = route else {
                return AnyView(NeedsNewerPage())
            }
            return AnyView(RecordComparePage(first: first, second: second, context: context))
        },
        ViewLine(route: .rerun) { route, _, context in
            guard case .rerun(let run, let step) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(RerunPage(run: run, step: step, context: context))
        },
        ViewLine(route: .safetyRecord) { _, _, context in
            AnyView(SafetyRecordPage(context: context))
        },
        ViewLine(route: .killTests) { _, _, context in AnyView(KillTestsPage(context: context)) },
        ViewLine(route: .parts) { _, _, context in AnyView(PartsPage(context: context)) },
        ViewLine(route: .machinery) { _, _, context in
            AnyView(SetMachineryPage(context: context))
        },
        ViewLine(route: .words) { _, _, context in AnyView(WordsPage(context: context)) },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
