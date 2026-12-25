// The dashboard's view of the skills: those the owner may want to change, then
// those used last.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The view, or where its read stands.
struct DashboardSkillsView: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let read = dashboardSkills(
            loader.state(Calls.skillList, SkillListParams()),
            sessions: context.source.store.sessions, now: context.now(), zone: context.zone)
        // A stack holds the read, since a list still loading is no view.
        VStack(alignment: .leading, spacing: Space.page) {
            SkillsShown(
                read: read,
                tryAgain: { Task { await loader.tryAgain(Calls.skillList, SkillListParams()) } }
            ) { shown in
                DashboardPart(heading: DashboardWords.toCheck) {
                    if shown.toCheck.isEmpty { Phrase(DashboardWords.nothingToCheck, .note) }
                    VStack(spacing: Space.inCard) {
                        ForEach(shown.toCheck) { DashboardSkillCard(skill: $0, context: context) }
                    }
                }
                DashboardLately(
                    heading: DashboardWords.skillsLately, uses: shown.lately, context: context)
            }
        }
        .holdingRead(Calls.skillList, SkillListParams(), in: loader)
    }
}

/// A skill to look at, why, and the button that opens it.
private struct DashboardSkillCard: View {
    let skill: DashboardSkill
    let context: ScreenContext

    var body: some View {
        ListRow(
            title: { RecordTextView(skill.name, role: .itemTitle) },
            detail: { Phrase(skill.why, .itemDetail) },
            trailing: {
                Button(action: { context.navigation.open(.skill(skill.id)) }) {
                    Text(verbatim: DashboardWords.look.text)
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!context.opens(.skill(skill.id)))
            }
        )
        .onWhiteSheet(padding: Space.cards)
    }
}
