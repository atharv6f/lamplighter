// A job's rehearsal: what a rehearsal is and "Rehearse it", then what the long
// work is doing, then what the rehearsal showed: what it would have replied,
// what it would have done in the world, each refused, and what it used, with
// links to read it step by step and to change the job.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of a job's rehearsal.
struct JobRehearseScreen: View {
    let context: ScreenContext
    let job: JobId
    @State private var rehearsing: JobRehearsing

    static let line = ViewLine(route: .jobRehearse) { route, _, context in
        guard case .jobRehearse(let job) = route else { return AnyView(EmptyView()) }
        return AnyView(
            JobRehearseScreen(context: context, job: job).id(ObjectIdentifier(context.source)))
    }

    /// The window's seed may name a rehearsal to follow, as a picture does.
    static let followed = "jobs.rehearsal"

    init(context: ScreenContext, job: JobId) {
        self.context = context
        self.job = job
        let rehearsing = JobRehearsing(job: job, store: context.source.store, acts: context.acts)
        if case .string(let id) = context.local[Self.followed] {
            rehearsing.follow(OperationId(rawValue: id))
        }
        _rehearsing = State(initialValue: rehearsing)
    }

    private var name: JobsLine { JobsLine([.record(RecordText(job.rawValue))]) }

    var body: some View {
        PlacePage(
            title: {
                JobsLineView(JobsLine(JobRehearseWords.rehearsalOf) + name, role: .pageTitle)
            },
            back: { JobsBackLink(name) { context.navigation.back() } },
            lead: { Phrase(lead, .lead) }
        ) {
            switch rehearsing.stage {
            case .idle:
                EmptyView()
            case .rehearsing(let work):
                VStack(alignment: .leading, spacing: Space.related) {
                    Outcome(.work, JobRehearseWords.rehearsing)
                    if let line = work.line {
                        MarkedTextView(line, role: .note, outsideLabel: JobsWords.fromTheService)
                    }
                }
            case .failed(let failure):
                VStack(alignment: .leading, spacing: Space.related) {
                    Outcome(.fail, JobRehearseWords.didNotFinish)
                    if let failure {
                        MarkedTextView(
                            failure.message, role: .note, outsideLabel: JobsWords.fromTheService)
                    }
                }
            case .rehearsed(let rehearsal):
                JobRehearsalView(rehearsal: rehearsal)
            }
            actions
        }
        // Nothing is sent again from a page the owner left.
        .onDisappear { rehearsing.rehearsing?.leave() }
    }

    private var lead: AppWords {
        if case .rehearsed = rehearsing.stage { return JobRehearseWords.leadAfter }
        return JobRehearseWords.leadBefore
    }

    @ViewBuilder private var actions: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            FlowRow(spacing: Space.blocks) {
                if let control = rehearsing.rehearsing {
                    ActButton(
                        isRehearsed ? JobRehearseWords.again : JobRehearseWords.rehearse,
                        kind: isRehearsed ? .line : .ink,
                        state: control.state == .sending || isRunning ? .sending : .ready
                    ) {
                        Task { await rehearsing.rehearse() }
                    }
                }
                if case .rehearsed(let rehearsal) = rehearsing.stage,
                    context.opens(.chat(rehearsal.session))
                {
                    Button(JobRehearseWords.stepByStep.text) {
                        context.navigation.open(.chat(rehearsal.session))
                    }
                    .buttonStyle(.canvas(.line))
                }
                if context.opens(.jobEdit(job)) {
                    Button(JobRehearseWords.changeTheJob.text) {
                        context.navigation.open(.jobEdit(job))
                    }
                    .buttonStyle(.canvas(.line))
                }
            }
            if let control = rehearsing.rehearsing,
                let after = actAfter(
                    control.state, canTryAgain: control.canTryAgain,
                    proofNotPossible: control.proofNotPossible)
            {
                ActAfterLines(after, drawing: [.tryAgain]) { _ in
                    Task { await control.tryAgain() }
                }
            }
        }
    }

    private var isRehearsed: Bool {
        if case .rehearsed = rehearsing.stage { return true }
        return false
    }

    private var isRunning: Bool {
        if case .rehearsing = rehearsing.stage { return true }
        return false
    }
}

/// What a rehearsal that ended showed.
private struct JobRehearsalView: View {
    let rehearsal: Rehearsal

    var body: some View {
        let facts = jobRehearsalFacts(rehearsal)
        if let sawNothing = facts.sawNothing {
            Notice(sawNothing)
        }
        if let line = facts.line {
            LabelledPart(JobRehearseWords.wouldHaveSaid) {
                WrittenText(
                    line, roles: .written(body: .jobsRunLine),
                    outsideLabel: JobsWords.fromOutside)
            }
        }
        RowGroup(JobRehearseWords.and) {
            Phrase(facts.refused, .itemTitle)
            if let used = facts.used {
                Phrase(used, .itemTitle)
            }
        }
    }
}

/// The words only this page says.
enum JobRehearseWords {
    static let rehearsalOf: AppWords = "Rehearsal of "
    static let leadBefore: AppWords =
        "A rehearsal runs the job once with every change and every outward action refused, outward reads too, and shows what it would have done. Nothing changes and nothing is sent. It uses a model, so it counts against your limits."
    static let leadAfter: AppWords =
        "Lamplighter ran the job with every change and every outward action refused. This is what it would have done. Nothing has changed, and nothing was sent."
    static let rehearse: AppWords = "Rehearse it"
    static let again: AppWords = "Rehearse it again"
    static let rehearsing: AppWords = "Rehearsing"
    static let didNotFinish: AppWords = "The rehearsal did not finish"
    static let wouldHaveSaid: AppWords = "What it would have said"
    static let and: AppWords = "And"
    static let stepByStep: AppWords = "Read it step by step"
    static let changeTheJob: AppWords = "Change the job"
}
