// "Run again from a step": the run and the model call picked, then the two
// ways to see what it would have done: ask the model again, which runs no
// tool, or carry on in rehearsal, where every change and outward action is
// refused and saved as "would have". Each is long work the page follows.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Run again from a step.
struct RerunPage: View {
    let run: RunId
    let context: ScreenContext
    /// The call the route named, until the owner picks another.
    @State private var step: Int
    @State private var askAgain: ActControl<RerunAskAgainParams, RerunAskAgainReturns>?
    @State private var fromStep: ActControl<RerunFromStepParams, RerunFromStepReturns>?
    /// The call each act was last pressed on. Its work is shown only while
    /// that call is the one picked, so a result is never drawn under another
    /// call.
    @State private var askedAt: Int?
    @State private var rehearsedAt: Int?

    init(run: RunId, step: Int, context: ScreenContext) {
        self.run = run
        self.context = context
        _step = State(initialValue: step)
        _askAgain = State(initialValue: context.acts?.control(for: Calls.rerunAskAgain))
        _fromStep = State(initialValue: context.acts?.control(for: Calls.rerunFromStep))
    }

    var body: some View {
        let loader = context.source.loader
        let runParams = RunGetParams(run: run)
        PlacePage(
            RerunWords.title, width: .wide,
            back: { DeveloperBack(navigation: context.navigation) }
        ) {
            Held({
                rerunState(
                    step: step, run: loader.state(Calls.runGet, runParams),
                    askAgain: askedAt == step ? askAgain?.result?.operation : nil,
                    fromStep: rehearsedAt == step ? fromStep?.result?.operation : nil,
                    store: context.source.store, now: context.now(), zone: context.zone)
            }) { state in
                head(state).zIndex(1)
                RerunCard(title: RerunWords.askAgain, detail: RerunWords.askAgainDetail) {
                    ActButton(
                        RerunWords.askAgainButton, kind: .ink,
                        state: askAgain?.state.developerButton ?? .ready, action: pressAskAgain
                    )
                    .disabled(askAgain == nil)
                    if let askAgain {
                        DeveloperActLines(
                            control: askAgain, zone: context.zone, pressAgain: pressAskAgain)
                    }
                    DeveloperWorkLine(work: state.askAgain)
                    if case .done(let asked) = state.askAgain {
                        RerunAskedView(asked: asked)
                    }
                }
                RerunCard(title: RerunWords.fromStep, detail: RerunWords.fromStepDetail) {
                    ActButton(
                        RerunWords.fromStepButton, kind: .line,
                        state: fromStep?.state.developerButton ?? .ready, action: pressFromStep
                    )
                    .disabled(fromStep == nil)
                    if let fromStep {
                        DeveloperActLines(
                            control: fromStep, zone: context.zone, pressAgain: pressFromStep)
                    }
                    DeveloperWorkLine(work: state.fromStep)
                    if case .done(let rehearsed) = state.fromStep {
                        RerunRehearsedView(first: run, rehearsed: rehearsed, context: context)
                    }
                }
                Phrase(RerunWords.foot, .note)
            }
        }
        .holdingRead(Calls.runGet, runParams, in: loader)
    }

    /// The run, and the model call picked.
    private func head(_ state: RerunState) -> some View {
        HStack(spacing: Space.blocks) {
            if let name = state.run {
                Phrase(RerunWords.theRun, .note)
                DeveloperRunNameView(name: name, role: .pairValue)
            }
            Phrase(RerunWords.atStep, .note)
            DeveloperPicker {
                Text(verbatim: AppWords(state.step).text)
            } entries: { close in
                ForEach(state.steps, id: \.self) { each in
                    DeveloperPickEntry(chosen: each == state.step) {
                        step = each
                        close()
                    } words: {
                        Phrase(AppWords(each), .pairValue)
                    }
                }
            }
        }
    }

    private func pressAskAgain() {
        askedAt = step
        Task { await askAgain?.press(RerunAskAgainParams(run: run, step: step)) }
    }

    private func pressFromStep() {
        rehearsedAt = step
        Task { await fromStep?.press(RerunFromStepParams(run: run, step: step)) }
    }
}

/// One of the two ways, in its card.
private struct RerunCard<Content: View>: View {
    let title: AppWords
    let detail: AppWords
    let content: Content

    init(title: AppWords, detail: AppWords, @ViewBuilder content: () -> Content) {
        self.title = title
        self.detail = detail
        self.content = content()
    }

    var body: some View {
        SettingsCard {
            VStack(alignment: .leading, spacing: Space.inCard) {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(title, .itemTitle)
                    Phrase(detail, .itemDetail)
                }
                content
            }
            .padding(.vertical, Space.related)
        }
    }
}

/// What the model answered when asked again.
private struct RerunAskedView: View {
    let asked: RerunAskedAgain

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            LabelledPart(RerunWords.reply) {
                WrittenText(
                    asked.reply, roles: .written(body: .pairValue),
                    outsideLabel: ShellWords.fromOutside)
            }
            LabelledPart(RerunWords.calls) {
                if asked.calls.isEmpty {
                    Phrase(RerunWords.noCalls, .note)
                }
                FlowRow(spacing: Space.blocks) {
                    ForEach(Array(asked.calls.enumerated()), id: \.offset) { _, call in
                        RecordTextView(call, role: .note)
                    }
                }
            }
            Phrase(asked.same, .note)
            Phrase(RerunWords.cost + asked.cost, .note)
        }
    }
}

/// What the rehearsal did, and the way to compare it with the first run.
private struct RerunRehearsedView: View {
    let first: RunId
    let rehearsed: RerunRehearsed
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Phrase(rehearsed.refused, .note)
            if rehearsed.sawNothing {
                Phrase(RerunWords.sawNothing, .note)
            }
            let compare = Route.recordCompare(first: first, second: rehearsed.run)
            if context.opens(compare) {
                TextLink(RerunWords.compare) { context.navigation.open(compare) }
            }
        }
    }
}

/// The page's words.
private enum RerunWords {
    static let title: AppWords = "Run again from a step"
    static let theRun: AppWords = "The run"
    static let atStep: AppWords = "at model call"
    static let askAgain: AppWords = "Ask the model again"
    static let askAgainDetail: AppWords =
        "Sends this one model call again, as saved. No tool runs at all. Would the model have"
        + " decided differently here?"
    static let askAgainButton: AppWords = "Ask again"
    static let fromStep: AppWords = "Re-run from here"
    static let fromStepDetail: AppWords =
        "Carries on from this step in rehearsal. Reads run for real, and every change and every"
        + " outward action is refused and saved as \"would have\". Where would the run have gone?"
    static let fromStepButton: AppWords = "Re-run in rehearsal"
    static let reply: AppWords = "What it wrote this time"
    static let calls: AppWords = "The tools it asked for. None ran"
    static let noCalls: AppWords = "None"
    static let cost: AppWords = "Asking cost "
    static let sawNothing: AppWords =
        "It needed the web or an account, which a rehearsal cannot reach, so it saw nothing there."
    static let compare: AppWords = "Compare it with the first run"
    static let foot: AppWords =
        "Both are saved beside the first run, marked as re-runs, never mixed with real ones, and"
        + " can be compared with it step by step. Reads in a rehearsal see today's files, not the"
        + " files as they were then. A re-run of a private chat uses only the model on this Mac."
}
