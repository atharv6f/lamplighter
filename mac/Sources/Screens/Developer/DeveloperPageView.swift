// The Developer page: the tools that look into a run, the evidence, and the
// parts. A row is drawn only when the gate opens the page it leads to.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The Developer page.
struct DeveloperPage: View {
    let context: ScreenContext
    /// Whether the page opens brought to the trial copy's row, the last on
    /// a page taller than most windows.
    let atTrial: Bool

    var body: some View {
        let loader = context.source.loader
        let day = RecordDayParams(day: developerToday(context.now()))
        Held({
            developerPageState(
                day: loader.state(Calls.recordDay, day),
                settings: loader.state(Calls.settingsGet, SettingsGetParams()),
                trial: context.trial?.state)
        }) { state in
            ScrollViewReader { page in
                PlacePage(
                    DeveloperWords.title, lead: { Phrase(DeveloperWords.Page.lead, .lead) }
                ) {
                    RowGroup(DeveloperWords.Page.lookIntoARun) {
                        ListRow {
                            Text(verbatim: DeveloperWords.Page.traces.text)
                        } detail: {
                            Text(verbatim: DeveloperWords.Page.tracesDetail.text)
                        } trailing: {
                            // The trial app and a picture have no opener, so
                            // there the link opens nothing.
                            if let phoenix = state.phoenix {
                                OutLink(DeveloperWords.Page.openPhoenix) {
                                    guard let opener = context.opener else { return }
                                    Task { _ = await opener.open(phoenix) }
                                }
                            }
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
                            DeveloperWords.Page.killTests,
                            detail: DeveloperWords.Page.killTestsDetail,
                            to: .killTests)
                        goRow(
                            DeveloperWords.Page.machinery,
                            detail: DeveloperWords.Page.machineryDetail,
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
                        DeveloperTrialRowView(row: state.trial) { context.trial?.open() }
                            .id(DeveloperTrialMark.row)
                    }
                }
                .onAppear {
                    if atTrial { page.scrollTo(DeveloperTrialMark.row, anchor: .center) }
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

/// The trial copy's row, as the page scrolls to it.
private enum DeveloperTrialMark: Hashable {
    case row
}

/// The trial copy's row: a press opens it, unless it is being opened or
/// cannot be opened from here.
private struct DeveloperTrialRowView: View {
    let row: DeveloperTrialRow
    let open: @MainActor () -> Void

    var body: some View {
        switch row {
        case .opens:
            GoRow(DeveloperWords.Page.trial, detail: DeveloperWords.Page.trialDetail) {
                open()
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
                    open()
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
