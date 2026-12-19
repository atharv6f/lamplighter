// The page "Skills": every skill, each row with who wrote it or where it
// stands, a skill left out at the top with its reason, and the row at the
// foot that opens "Improvement". A row opens the skill, or the suggestion it
// is part of.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page "Skills".
struct SkillsPage: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .skills) { _, _, context in
        AnyView(SkillsPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        let state = skillsListState(
            skills: loader.state(Calls.skillList, SkillListParams()),
            candidates: loader.state(Calls.candidateList, CandidateListParams()))
        PlacePage(
            SkillsWords.skills,
            action: {
                // A chat in which the owner says what to learn, from the home
                // page's composer.
                Button(action: { context.navigation.openHome(choosing: SkillsStart.name) }) {
                    Text(verbatim: SkillsWords.newSkill.text)
                }
                .buttonStyle(.canvas(.line))
                .off(context.acts == nil ? ActWords.notRunning : nil)
            },
            lead: { Phrase(SkillsWords.skillsLead, .lead) }
        ) {
            SkillsShown(read: state.skills, tryAgain: tryAgain) { rows in
                if let none = state.noSkills {
                    Phrase(none, .lead)
                } else {
                    RowList {
                        ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                            SkillsRowView(row: row, context: context)
                        }
                    }
                }
            }
            if context.opens(.improvement) {
                SettingsGroup {
                    SettingsLinkRow(
                        title: { Phrase(SkillsWords.improvement, .itemTitle) },
                        detail: { Phrase(SkillsWords.improvementRow, .itemDetail) },
                        action: { context.navigation.open(.improvement) })
                }
            }
        }
        .holdingRead(Calls.skillList, SkillListParams(), in: loader)
        .holdingRead(Calls.candidateList, CandidateListParams(), in: loader)
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task {
            await loader.tryAgain(Calls.skillList, SkillListParams())
            await loader.tryAgain(Calls.candidateList, CandidateListParams())
        }
    }
}

/// One skill's row: pressable, with a chevron, when the gate opens its page.
private struct SkillsRowView: View {
    let row: SkillsRow
    let context: ScreenContext

    var body: some View {
        if context.opens(row.opens) {
            Button(action: { context.navigation.open(row.opens) }) {
                words(chevron: true).contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
        } else {
            words(chevron: false)
        }
    }

    private func words(chevron: Bool) -> some View {
        ListRow(
            title: { RecordTextView(row.name, role: .itemTitle) },
            detail: {
                MarkedTextView(
                    inRow: row.description, role: .itemDetail,
                    outsideLabel: ShellWords.fromOutside)
                if let stage = row.stage { Phrase(stage, .itemDetail) }
                if let problem = row.problem {
                    MarkedTextView(
                        inRow: problem, role: .itemDetail, outsideLabel: ShellWords.fromOutside)
                }
            },
            trailing: {
                HStack(spacing: Space.inCard) {
                    switch row.tag {
                    case .waitsForYou: Outcome(.needs, SkillsWords.waitsForYou)
                    case .said(let value): ShownValueView(value, role: .said)
                    }
                    if chevron { Chevron() }
                }
            })
    }
}
