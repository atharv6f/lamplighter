// The book of experiments: every run on the practice tasks and every
// decision of the gate, newest first, read a page at a time as the owner
// scrolls. An experiment opens in place on the tasks whose result it
// changed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of experiments.
struct ExperimentsPage: View {
    let context: ScreenContext
    /// The experiment opened in place, if any.
    @State private var opened: String?

    /// The route's view line.
    static let line = ViewLine(route: .experiments) { _, _, context in
        AnyView(ExperimentsPage(context: context))
    }

    var body: some View {
        let loader = context.source.loader
        let params = ExperimentListParams()
        let state = experimentsState(loader.list(Calls.experimentList, params), zone: context.zone)
        PlacePage(
            SkillsWords.experiments,
            back: {
                // Named for the page it came from: the developer settings, or
                // the page of improvement.
                SkillsBack(
                    words: context.navigation.settingsOpenedFrom?.entry.words
                        ?? SkillsWords.improvement,
                    route: .improvement, navigation: context.navigation)
            },
            lead: { Phrase(SkillsWords.experimentsLead, .lead) }
        ) {
            SkillsShown(read: state.book, tryAgain: tryAgain) { rows in
                VStack(alignment: .leading, spacing: Space.inCard) {
                    RowList {
                        ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                            ExperimentsRowView(
                                row: row, isOpen: opened == row.id, loader: loader,
                                press: { opened = opened == row.id ? nil : row.id }
                            )
                            .onAppear {
                                // The last row in view: the next page, when
                                // the book has one.
                                if row.id == rows.last?.id {
                                    Task { await loader.readMore(Calls.experimentList, params) }
                                }
                            }
                        }
                    }
                    if case .failed = state.more {
                        SkillsReadFailed {
                            Task { await loader.readMore(Calls.experimentList, params) }
                        }
                    }
                    Phrase(SkillsWords.experimentsFoot, .note)
                }
            }
        }
        .holdingList(Calls.experimentList, params, in: loader)
    }

    private func tryAgain() {
        let loader = context.source.loader
        Task { await loader.tryAgain(Calls.experimentList, ExperimentListParams()) }
    }
}

/// One experiment: when, what it compares, what it found, and the gate's
/// word. Pressed, it opens on the tasks it changed.
private struct ExperimentsRowView: View {
    let row: ExperimentsRow
    let isOpen: Bool
    let loader: ReadLoader
    let press: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            Button(action: press) {
                HStack(alignment: .top, spacing: Space.inCard) {
                    Phrase(row.when, .said).frame(width: 64, alignment: .leading)
                    ListRow(
                        title: {
                            MarkedTextView(
                                inRow: row.what, role: .itemTitle,
                                outsideLabel: ShellWords.fromOutside)
                        },
                        detail: { Phrase(row.detail, .itemDetail) },
                        trailing: {
                            if let outcome = row.outcome {
                                SkillsOutcome(outcome, verdict: row.verdict)
                            }
                        })
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            if isOpen {
                ExperimentTasks(id: row.id, loader: loader)
                    .padding(.leading, Space.page + Space.parts)
            }
        }
    }
}

/// The tasks an opened experiment changed, held while it is open.
private struct ExperimentTasks: View {
    let id: String
    let loader: ReadLoader

    var body: some View {
        let params = ExperimentGetParams(experiment: id)
        SkillsShown(
            read: experimentTasks(loader.state(Calls.experimentGet, params)),
            tryAgain: { Task { await loader.tryAgain(Calls.experimentGet, params) } }
        ) { tasks in
            if tasks.isEmpty {
                Phrase(SkillsWords.noTaskChanged, .note)
            } else {
                VStack(alignment: .leading, spacing: Space.related) {
                    ForEach(Array(tasks.enumerated()), id: \.offset) { _, task in
                        HStack(spacing: Space.related) {
                            RecordTextView(task.task, role: .detailValue)
                            Phrase(SkillsWords.before, .detailName)
                            RecordTextView(task.before, role: .detailValue)
                            Phrase(SkillsWords.after, .detailName)
                            RecordTextView(task.after, role: .detailValue)
                        }
                    }
                }
            }
        }
        .holdingRead(Calls.experimentGet, params, in: loader)
    }
}
