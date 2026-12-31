// On a job's page whose last run failed, under the head: the service's notice
// with "Run it again", each try with its check's verdict and what they cost,
// the reply that reached the owner marked as failed, and a link to the check.
// The tries are the runs of that run's own chat, read from its timeline.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What a job's last run tried, when it failed.
struct JobFailedView: View {
    let context: ScreenContext
    let job: JobId
    let occurrence: Occurrence
    let session: SessionId
    @State private var again: ActControl<RunAgainParams, RunAgainReturns>?

    init(context: ScreenContext, job: JobId, occurrence: Occurrence, session: SessionId) {
        self.context = context
        self.job = job
        self.occurrence = occurrence
        self.session = session
        _again = State(initialValue: context.acts?.control(for: Calls.runAgain))
    }

    var body: some View {
        let loader = context.source.loader
        VStack(alignment: .leading, spacing: Space.parts) {
            switch loader.chatSoFar(session) {
            case .notAsked, .loading:
                EmptyView()
            case .failed(let failure):
                JobsReadFailedView(failure) {
                    Task { await loader.readChatAgain(session) }
                }
            case .loaded(let chat):
                drawn(
                    jobFailedFacts(
                        occurrence, items: chat.items, runs: chat.runs, now: context.now(),
                        zone: context.zone))
            }
        }
        .holdingChat(session, in: loader)
        .holdingModels(in: loader)
        // Nothing is sent again from a page the owner left.
        .onDisappear { again?.leave() }
    }

    @ViewBuilder private func drawn(_ facts: JobFailedFacts) -> some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            notice(facts.notice)
            if let again,
                let after = actAfter(
                    again.state, canTryAgain: again.canTryAgain,
                    proofNotPossible: again.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain]) { _ in
                    Task { await again.tryAgain() }
                }
            }
        }
        RowGroup(facts.heading, note: facts.cost) {
            ForEach(Array(facts.tries.enumerated()), id: \.offset) { _, row in
                JobTryRowView(row: row)
            }
        }
        if let reply = facts.reply {
            VStack(alignment: .leading, spacing: Space.blocks) {
                Phrase(JobsWords.replyMarkedFailed, .label)
                OutsideBox(from: JobsWords.checkDidNotAccept) {
                    WrittenText(
                        reply, roles: .written(body: .jobsReply),
                        outsideLabel: JobsWords.fromOutside)
                }
            }
        }
        if context.opens(.jobCheck(job)) {
            TextLink(JobsWords.itsCheck) { context.navigation.open(.jobCheck(job)) }
        }
    }

    /// The notice, with "Run it again" where the source takes acts and the
    /// run is known.
    @ViewBuilder private func notice(_ words: AppWords) -> some View {
        if let again, let run = occurrence.run {
            Notice(words) {
                Button(JobsWords.runItAgain.text) {
                    Task { await again.press(RunAgainParams(run: run)) }
                }
                .buttonStyle(.canvas(.line, height: .small))
                .disabled(!again.state.isAtAnEnd)
                changeModel
            }
        } else {
            Notice(words)
        }
    }

    /// When no model gave an answer, the way to give the job another.
    @ViewBuilder private var changeModel: some View {
        let source = context.source
        if let run = occurrence.run, let ended = source.noAnswer(run),
            let page = source.offers(for: ended, in: session)?.changeModel, context.opens(page)
        {
            Button(NoAnswerWords.changeModel.text) { context.navigation.open(page) }
                .buttonStyle(.canvas(.line, height: .small))
        }
    }
}

/// One try: when it started, who made it and what its check found, and the
/// check's verdict.
private struct JobTryRowView: View {
    let row: JobTryRow

    var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            When(row.when, width: 72)
            VStack(alignment: .leading, spacing: Space.inControl) {
                // Beside its verdict in a narrow column it takes a second line.
                Phrase(row.who, .jobsTryWho).fixedSize(horizontal: false, vertical: true)
                if let text = row.text {
                    MarkedTextView(text, role: .jobsTryText, outsideLabel: JobsWords.fromOutside)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            JobsOutcomeView(row.outcome)
        }
    }
}
