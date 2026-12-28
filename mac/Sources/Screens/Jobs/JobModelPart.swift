// The model of a job on its form, and what picking a paid one sends of a job
// that is kept on this Mac so far.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The job's model with the list of the others, and under it whom what the job
/// has read is sent to.
struct JobModelPart: View {
    @Bindable var flow: JobsFormFlow
    let loader: ReadLoader

    var body: some View {
        let sentTo = loader.sentTo(flow.values)
        if let models = loader.jobModels(for: flow.values) {
            VStack(alignment: .leading, spacing: Space.related) {
                SettingsGroup(JobModelWords.model) {
                    SettingsRow(
                        title: { Text(verbatim: JobModelWords.answersWith.text) },
                        control: { pick(models) })
                }
                line(sentTo)
            }
        } else {
            line(sentTo)
        }
    }

    @ViewBuilder private func line(_ paid: PaidModel?) -> some View {
        if let paid { AccountLineView(SendingWords.whatTheJobRead(to: paid), role: .note) }
    }

    private func pick(_ models: JobModels) -> some View {
        PickButton(
            JobModelWords.model, chosen: String(JobModelWords.named(models.chosen).characters)
        ) {
            Text(JobModelWords.named(models.chosen))
        } entries: { close in
            ForEach(Array(models.choices.enumerated()), id: \.offset) { _, choice in
                MenuEntry(
                    label: Text(JobModelWords.named(choice)),
                    mark: choice == models.chosen ? .chosen : .none
                ) {
                    flow.values.model = choice.own
                    close()
                }
            }
        }
    }
}

/// The words of a job's model.
@MainActor private enum JobModelWords {
    static let model: AppWords = "Model"
    static let answersWith: AppWords = "Runs on"
    /// After the main model's name.
    static let main: AppWords = " (main model)"

    /// The model's name, and that it is the main one.
    static func named(_ choice: JobModelChoice) -> AttributedString {
        let name = RecordTextView.drawn(choice.model)
        return choice.isMain ? name + AttributedString(main.text) : name
    }
}
