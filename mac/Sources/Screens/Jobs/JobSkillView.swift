// The skill on a job's form, new or a change: one pick from the skills in use,
// or none.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The pick of a job's skill, drawn once there is one to pick. The page it is
/// on holds the read, with `holdingSkills`, for the reason `JobAccountsGroup`
/// gives.
struct JobSkillPart: View {
    @Bindable var flow: JobsFormFlow
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let skills = loader.state(Calls.skillList, SkillListParams())
        let held = flow.values.skill
        let choices = jobsSkillChoices(skills, holding: held)
        if case .failed = skills {
            LabelledPart(JobsWords.skill) {
                MemoryReadFailed {
                    Task { await loader.tryAgain(Calls.skillList, SkillListParams()) }
                }
            }
        } else if let chosen = choices.first(where: { $0.id == held }) {
            LabelledPart(JobsWords.skill) {
                PickButton(
                    JobsWords.skill, chosen: String(JobsLineView.drawn(chosen.words).characters)
                ) {
                    Text(JobsLineView.drawn(chosen.words))
                } entries: { close in
                    ForEach(choices) { choice in
                        MenuEntry(
                            label: Text(JobsLineView.drawn(choice.words)),
                            mark: choice.id == held ? .chosen : .none
                        ) {
                            flow.values.skill = choice.id
                            close()
                        }
                    }
                }
            }
        }
    }
}

extension View {
    /// Holds the skills a job's form offers, while a page that has it is on
    /// screen.
    func holdingSkills(in loader: ReadLoader) -> some View {
        holdingRead(Calls.skillList, SkillListParams(), in: loader)
    }
}
