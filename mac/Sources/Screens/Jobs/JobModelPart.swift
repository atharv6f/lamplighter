// The model of a job, on its form and on its page, and what picking a paid one
// sends of a job that is kept on this Mac so far.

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
                        title: { Text(verbatim: JobsWords.runsOn.text) },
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
        JobModelPick(models: models) { flow.values.model = $0.own }
    }
}

/// On a job's page: the model it runs on, which a pick changes at once, whom
/// that sends what the job kept on this Mac, and how the change went.
struct JobModelRow: View {
    let change: JobModelChange
    let job: Job
    /// Whether a run of the job is at work, which keeps the model it has.
    let isAtWork: Bool
    /// Runs the job once now. None where that is not offered.
    let runNow: (() -> Void)?
    let context: ScreenContext

    var body: some View {
        // A stack holds the reads, since a model not known yet is no view.
        VStack(alignment: .leading, spacing: Space.related) {
            if let set = change.set, let models = context.source.loader.jobModels(of: job) {
                HStack(spacing: Space.related) {
                    Phrase(JobsWords.runsOn, .itemDetail)
                    JobModelPick(models: models) { pick($0) }
                        .disabled(!set.state.isAtAnEnd)
                }
                if let asked = change.asked { confirm(asked) }
                if set.state == .done { whenItHolds }
                PageActAfter(control: set, zone: context.zone, pressAgain: nil)
            }
        }
        .holdingModels(in: context.source.loader)
    }

    private func pick(_ choice: JobModelChoice) {
        let paid = context.source.loader.sentTo(job, given: choice)
        Task { await change.pick(choice, sentTo: paid) }
    }

    private func confirm(_ asked: JobModelToConfirm) -> some View {
        ComposerNote {
            AccountLineView(SendingWords.whatTheJobRead(to: asked.paid), role: .itemDetail)
        } actions: {
            Button(SendingWords.cancel.text) { change.keep() }
                .buttonStyle(.canvas(.line, height: .small))
            Button {
                Task { await change.sendOut() }
            } label: {
                // One plain text, which takes the button's own colour.
                Text(
                    AttributedString(NoAnswerWords.use.text)
                        + RecordTextView.drawn(asked.paid.model)
                )
                .lineLimit(1)
            }
            .buttonStyle(.canvas(.ink, height: .small))
        }
    }

    /// From when the new model answers, and the way to see it at once.
    @ViewBuilder private var whenItHolds: some View {
        if isAtWork {
            Phrase(JobsWords.fromTheNextRun, .note)
        } else {
            FlowRow(spacing: Space.inControl) {
                Phrase(JobsWords.nextRunUsesIt, .note)
                if let runNow { TextLink(JobsWords.runNow, action: runNow) }
            }
        }
    }
}

/// The model a job has, a button that opens the list of the others.
private struct JobModelPick: View {
    let models: JobModels
    let pick: (JobModelChoice) -> Void

    var body: some View {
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
                    close()
                    if choice != models.chosen { pick(choice) }
                }
            }
        }
    }
}

/// The words of a job's model.
@MainActor private enum JobModelWords {
    static let model: AppWords = "Model"
    /// After the main model's name.
    static let main: AppWords = " (main model)"

    /// The model's name, and that it is the main one.
    static func named(_ choice: JobModelChoice) -> AttributedString {
        let name = RecordTextView.drawn(choice.model)
        return choice.isMain ? name + AttributedString(main.text) : name
    }
}
