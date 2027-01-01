// A check in the chat it lives in: its name, that it is in Jobs too, and one
// press that stops it for now or has it look again. Once what ends it has come, it is
// asked whether it is finished, at the chat's end, where the reason stands. The row
// goes when the check does, so what it says is always so.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// "The lease", with "Pause".
struct CheckRowView: View {
    let check: JobId
    /// Whether it may ask here whether it is finished.
    let asks: Bool
    let context: ScreenContext
    @State private var acts: CheckActs

    init(check: JobId, asks: Bool, context: ScreenContext) {
        self.check = check
        self.asks = asks
        self.context = context
        _acts = State(initialValue: CheckActs(job: check, acts: context.acts))
    }

    var body: some View {
        // A stack holds the read, since a row not known yet is no view.
        VStack(alignment: .leading, spacing: Space.related) {
            if let job { card(job) }
            CheckActsAfter(acts: acts, zone: context.zone)
        }
        .holdingRead(Calls.jobList, JobListParams(), in: context.source.loader)
        .onDisappear { acts.leave() }
    }

    private var job: Job? {
        guard
            case .loaded(let list) = context.source.loader.state(Calls.jobList, JobListParams())
        else { return nil }
        return list.jobs.first { $0.id == check }
    }

    private func card(_ job: Job) -> some View {
        let power = checkPower(job, now: context.now(), zone: context.zone)
        // Over once and for all, it asks nothing.
        let over = asks && power != .ended ? job.watch?.over : nil
        return AnswerCard {
            TileRow {
                Tile(.clock, .own)
            } title: {
                RecordTextView(jobsName(job), role: .itemTitle)
            } detail: {
                Phrase(over == nil ? standing(power) : CheckWords.looksFinished, .itemDetail)
            } trailing: {
                FlowRow(spacing: Space.related, packedTo: .trailing) {
                    if let over { answers(past: over) } else { turn(power) }
                }
                .fixedSize()
            }
        }
        .contextMenu {
            if context.canDelete(by: Calls.jobRemove) {
                DeleteEntry { context.askToDelete(check: job.id, named: jobsName(job)) }
            }
        }
    }

    private func standing(_ power: CheckPower) -> AppWords {
        switch power {
        case .on: CheckWords.alsoInJobs
        case .paused(let words): words
        case .ended: CheckWords.ended
        }
    }

    private func turn(_ power: CheckPower) -> some View {
        Button(CheckWords.turn(power).text) { Task { await acts.turn(on: !power.isOn) } }
            .buttonStyle(.canvas(.line, height: .small))
            .disabled(!acts.takesPress)
    }

    @ViewBuilder private func answers(past words: String) -> some View {
        Button(CheckWords.keepGoing.text) { Task { await acts.over.keepGoing(past: words) } }
            .buttonStyle(.canvas(.line, height: .small))
            .disabled(!acts.takesPress)
        Button(CheckWords.end.text) { Task { await acts.over.end() } }
            .buttonStyle(.canvas(.ink, height: .small))
            .disabled(!acts.takesPress)
    }
}

/// What the last press on a check came to, when it was not simply done.
struct CheckActsAfter: View {
    let acts: CheckActs
    let zone: DrawingZone

    var body: some View {
        if let pausing = acts.pausing {
            PageActAfter(control: pausing, zone: zone, pressAgain: nil)
        }
        if let resuming = acts.resuming {
            PageActAfter(control: resuming, zone: zone, pressAgain: nil)
        }
        if let ending = acts.over.ending {
            PageActAfter(control: ending, zone: zone, pressAgain: nil)
        }
        if let keeping = acts.over.keeping {
            PageActAfter(control: keeping, zone: zone, pressAgain: nil)
        }
    }
}
