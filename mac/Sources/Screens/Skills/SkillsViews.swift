// The skills and improvement area's view lines: the view of each of its route lines, and of
// each of its part lines.

import Core
import SwiftUI

/// The skills and improvement area's view lines.
enum SkillsViews {
    /// Its view lines.
    @MainActor static let lines: [ViewLine] = [
        SkillsPage.line, SkillPage.line, SkillWritePage.line, CandidatePage.line,
        ImprovementPage.line,
        ConfigsPage.line, ExperimentsPage.line,
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = [
        PartViewLine(line: SkillsRoutes.newSkillStart) { context in
            AnyView(SkillsStartPart(context: context))
        },
        pickList, picked, homePickList, homePicked, byTheCard,
    ]
    /// The bodies it plugs into the ask card.
    @MainActor static let cardBodies: [CardBodyLine] = [cardBody]
}
