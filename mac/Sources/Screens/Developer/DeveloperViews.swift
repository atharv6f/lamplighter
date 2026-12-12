// The developer's place area's view lines, and the Developer page: the tools
// that look into a run, the evidence, and the parts. A row is drawn only
// when the gate opens the page it leads to.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The developer's place area's view lines.
enum DeveloperViews {
    /// Its view lines.
    @MainActor static let lines = [
        ViewLine(route: .developer) { _, _, context in AnyView(DeveloperPage(context: context)) },
        ViewLine(route: .recordSent) { route, _, context in
            guard case .recordSent(let run) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(RecordSentPage(run: run, context: context))
        },
        ViewLine(route: .recordCompare) { route, _, context in
            guard case .recordCompare(let first, let second) = route else {
                return AnyView(NeedsNewerPage())
            }
            return AnyView(RecordComparePage(first: first, second: second, context: context))
        },
        ViewLine(route: .rerun) { route, _, context in
            guard case .rerun(let run, let step) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(RerunPage(run: run, step: step, context: context))
        },
        ViewLine(route: .safetyRecord) { _, _, context in
            AnyView(SafetyRecordPage(context: context))
        },
        ViewLine(route: .killTests) { _, _, context in AnyView(KillTestsPage(context: context)) },
        ViewLine(route: .parts) { _, _, context in AnyView(PartsPage(context: context)) },
        ViewLine(route: .machinery) { _, _, context in
            AnyView(SetMachineryPage(context: context))
        },
        ViewLine(route: .words) { _, _, context in AnyView(WordsPage(context: context)) },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}

/// The Developer page.
private struct DeveloperPage: View {
    let context: ScreenContext

    var body: some View {
        let loader = context.source.loader
        let day = RecordDayParams(day: developerToday(context.now()))
        Held({
            developerPageState(
                day: loader.state(Calls.recordDay, day),
                settings: loader.state(Calls.settingsGet, SettingsGetParams()), trial: nil)
        }) { state in
            PlacePage(
                DeveloperWords.Page.title, lead: { Phrase(DeveloperWords.Page.lead, .lead) }
            ) {
                RowGroup(DeveloperWords.Page.lookIntoARun) {
                    ListRow {
                        Text(verbatim: DeveloperWords.Page.traces.text)
                    } detail: {
                        Text(verbatim: DeveloperWords.Page.tracesDetail.text)
                    }
                    runRow(
                        DeveloperWords.Page.sent, detail: DeveloperWords.Page.sentDetail,
                        to: state.newestRun.map { Route.recordSent($0) })
                    goRow(
                        DeveloperWords.Page.compare, detail: DeveloperWords.Page.compareDetail,
                        to: .recordCompare(first: nil, second: nil))
                    runRow(
                        DeveloperWords.Page.rerun, detail: DeveloperWords.Page.rerunDetail,
                        to: state.newestRun.map { Route.rerun($0, step: 1) })
                }
                RowGroup(DeveloperWords.Page.evidence) {
                    goRow(
                        DeveloperWords.Page.safetyRecord,
                        detail: DeveloperWords.Page.safetyRecordDetail, to: .safetyRecord)
                    goRow(
                        DeveloperWords.Page.killTests, detail: DeveloperWords.Page.killTestsDetail,
                        to: .killTests)
                    goRow(
                        DeveloperWords.Page.machinery, detail: DeveloperWords.Page.machineryDetail,
                        to: .machinery)
                    goRow(
                        DeveloperWords.Page.improvement,
                        detail: DeveloperWords.Page.improvementDetail, to: .improvement)
                    goRow(
                        DeveloperWords.Page.words, detail: DeveloperWords.Page.wordsDetail,
                        to: .words)
                }
                RowGroup(DeveloperWords.Page.build) {
                    goRow(
                        DeveloperWords.Page.parts, detail: DeveloperWords.Page.partsDetail,
                        to: .parts)
                    DeveloperTrialRowView(row: state.trial, open: {})
                }
            }
        }
        .holdingRead(Calls.recordDay, day, in: loader)
        .holdingRead(Calls.settingsGet, SettingsGetParams(), in: loader)
    }

    /// A row that opens a page, drawn only when the gate opens it.
    @ViewBuilder private func goRow(_ title: AppWords, detail: AppWords, to route: Route)
        -> some View
    {
        if context.opens(route) {
            GoRow(title, detail: detail) { context.navigation.open(route) }
        }
    }

    /// A row that opens a page about one run: today's newest. With no run
    /// yet it says so and opens nothing.
    @ViewBuilder private func runRow(_ title: AppWords, detail: AppWords, to route: Route?)
        -> some View
    {
        if let route {
            goRow(title, detail: detail, to: route)
        } else {
            ListRow {
                Text(verbatim: title.text)
            } detail: {
                Text(verbatim: DeveloperWords.Page.noRunYet.text)
            }
        }
    }
}

/// The trial copy's row: a press opens it, unless it is being opened or
/// cannot be opened from here.
private struct DeveloperTrialRowView: View {
    let row: DeveloperTrialRow
    let open: @MainActor () async -> Void

    var body: some View {
        switch row {
        case .opens:
            GoRow(DeveloperWords.Page.trial, detail: DeveloperWords.Page.trialDetail) {
                Task { await open() }
            }
        case .opening:
            ListRow {
                Text(verbatim: DeveloperWords.Page.trial.text)
            } detail: {
                Text(verbatim: DeveloperWords.Page.trialOpening.text)
            } trailing: {
                Dot(.work)
            }
        case .couldNotOpen(let problem):
            VStack(alignment: .leading, spacing: 6) {
                GoRow(DeveloperWords.Page.trial, detail: DeveloperWords.Page.trialDetail) {
                    Task { await open() }
                }
                DeveloperTrialProblemView(problem: problem)
            }
        case .notFromHere:
            ListRow {
                Text(verbatim: DeveloperWords.Page.trial.text)
            } detail: {
                Text(verbatim: DeveloperWords.Page.trialNotFromHere.text)
            }
        }
    }
}

/// Why the trial copy could not be opened.
private struct DeveloperTrialProblemView: View {
    let problem: DeveloperTrialProblem

    var body: some View {
        switch problem {
        case .didNotStart(let message):
            VStack(alignment: .leading, spacing: 4) {
                Outcome(.fail, DeveloperWords.Page.trialDidNotStart)
                if let message {
                    RecordTextView(message, role: .note)
                }
            }
        case .couldNotRun: Outcome(.fail, DeveloperWords.Page.trialCouldNotRun)
        case .unsafeFolder: Outcome(.fail, DeveloperWords.Page.trialUnsafeFolder)
        case .didNotLink: Outcome(.fail, DeveloperWords.Page.trialDidNotLink)
        }
    }
}
