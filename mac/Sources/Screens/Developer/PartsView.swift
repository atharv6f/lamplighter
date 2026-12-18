// "Swap a part": each connection point the core calls, the part that fills
// it now, and a run of its tests against a part of the owner's, picked as a
// file and run on the trial copy. One run goes at a time.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// Swap a part.
struct PartsPage: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        PlacePage(
            PartsWords.title, width: .wide,
            back: { DeveloperBack(navigation: context.navigation) },
            lead: { Phrase(PartsWords.lead, .lead) }
        ) {
            Held({ loader.state(Calls.selftestPoints, SelftestPointsParams()) }) { state in
                DeveloperReadView(state) {
                    Task { await loader.tryAgain(Calls.selftestPoints, SelftestPointsParams()) }
                } content: { answer in
                    PartsPoints(answer: answer, acts: context.acts, context: context)
                }
            }
        }
        .holdingRead(Calls.selftestPoints, SelftestPointsParams(), in: loader)
    }
}

/// The points, the press that runs a point's tests, and what the last run
/// showed.
private struct PartsPoints: View {
    let answer: SelftestPointsReturns
    let context: ScreenContext
    /// The page's one control: a run of one point's tests at a time.
    @State private var control: ActControl<SelftestPartParams, SelftestPartReturns>?
    /// The point whose tests were last run.
    @State private var ran: PartsPointKey?

    init(answer: SelftestPointsReturns, acts: ActRunner?, context: ScreenContext) {
        self.answer = answer
        self.context = context
        _control = State(initialValue: acts?.control(for: Calls.selftestPart))
    }

    var body: some View {
        Held({
            let started = ran.flatMap { key in
                control?.result.map { [key: $0.operation] }
            }
            return partsPoints(answer, started: started ?? [:], store: context.source.store)
        }) { points in
            RowGroup(PartsWords.points) {
                ForEach(Array(points.enumerated()), id: \.offset) { _, point in
                    PartsPointRow(
                        point: point, canRun: control != nil,
                        sending: control?.state.isAtAnEnd == false
                    ) { pickAndRun(point.key) }
                }
            }
            if let control {
                DeveloperActLines(control: control, zone: context.zone) {
                    if let ran { pickAndRun(ran) }
                }
            }
            ForEach(Array(points.enumerated()), id: \.offset) { _, point in
                if case .done(let run) = point.run, let failure = run.firstFailure {
                    LabelledPart(PartsWords.firstFailure) {
                        CodeBox {
                            MarkedTextView(
                                failure, role: .exact, outsideLabel: ShellWords.fromOutside)
                        }
                    }
                }
            }
        }
    }

    /// Asks the owner for their part's file, then runs the point's tests
    /// against it. Closing the panel runs nothing.
    private func pickAndRun(_ point: PartsPointKey) {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.message = PartsWords.pick.text
        guard panel.runModal() == .OK, let file = panel.url else { return }
        ran = point
        Task {
            await control?.press(partsTestParams(point, partFile: file.path(percentEncoded: false)))
        }
    }
}

/// One point: what it is, the part that fills it, and its run.
private struct PartsPointRow: View {
    let point: PartsPoint
    let canRun: Bool
    let sending: Bool
    let run: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            ListRow {
                RecordTextView(point.name, role: .itemTitle)
            } detail: {
                VStack(alignment: .leading, spacing: Space.inControl) {
                    MarkedTextView(point.line, role: .itemDetail, outsideLabel: PartsWords.service)
                    HStack(spacing: 0) {
                        Phrase(PartsWords.builtIn, .itemDetail)
                        RecordTextView(point.part, role: .itemDetail)
                        Phrase(". \(point.tests)", .itemDetail)
                    }
                }
            } trailing: {
                trailing
            }
            DeveloperWorkLine(work: point.run)
        }
    }

    @ViewBuilder private var trailing: some View {
        if case .done(let result) = point.run {
            Outcome(result.allPassed ? .pass : .fail, result.passed)
        } else {
            ActButton(
                PartsWords.run, kind: .line, height: .small, state: sending ? .sending : .ready,
                action: run
            )
            .disabled(!canRun)
        }
    }
}

/// The parts page's words.
private enum PartsWords {
    static let title: AppWords = "Swap a part"
    static let lead: AppWords =
        "Every part plugs in at a fixed connection point. Each point has one set of tests, and"
        + " the same tests run against the built-in part and against yours."
    static let points: AppWords = "Connection points"
    static let builtIn: AppWords = "In use: "
    static let run: AppWords = "Run its tests"
    static let firstFailure: AppWords = "The first test that failed"
    static let service: AppWords = "From the service"
    static let pick: AppWords = "Pick your part: its file or its folder."
}
