// The page of past questions, behind the foot of Needs you. It holds
// `question.history` and reads more as the owner nears the list's end.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of past questions.
struct ActivityQuestionsScreen: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .questionHistory) { _, _, context in
        AnyView(ActivityQuestionsScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let params = QuestionHistoryParams()
        let loader = context.source.loader
        PlacePage(
            ActivityWords.pastQuestionsTitle,
            back: {
                BackLink(ActivityWords.backToActivity) {
                    context.navigation.openTop(.activity)
                }
            },
            lead: { Phrase(ActivityWords.pastQuestionsLead, .lead) }
        ) {
            switch loader.list(Calls.questionHistory, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                ActivityCouldNotRead {
                    Task { await loader.tryAgain(Calls.questionHistory, params) }
                }
            case .loaded(let list):
                let state = activityQuestionsState(
                    list, store: context.source.store, now: context.now(), zone: context.zone)
                if state.thisWeek.isEmpty && state.earlier.isEmpty && state.more == .end {
                    Phrase(ActivityWords.noQuestions, .note)
                }
                if !state.thisWeek.isEmpty {
                    ActivityQuestionsGroup(label: ActivityWords.thisWeek, rows: state.thisWeek)
                }
                if !state.earlier.isEmpty {
                    ActivityQuestionsGroup(label: ActivityWords.earlier, rows: state.earlier)
                }
                ActivityListEnd(more: state.more) {
                    Task { await loader.readMore(Calls.questionHistory, params) }
                }
            }
        }
        .holdingList(Calls.questionHistory, params, in: loader)
    }
}

/// One group of past questions: its label and its rows.
private struct ActivityQuestionsGroup: View {
    let label: AppWords
    let rows: [ActivityQuestionRow]

    var body: some View {
        RowGroup(label) {
            ForEach(rows) { row in
                ListRow {
                    MarkedTextView(
                        row.summary, role: .itemTitle, outsideLabel: ShellWords.fromOutside)
                } detail: {
                    HStack(spacing: 0) {
                        ActivityNameView(name: row.name, role: .itemDetail)
                        Phrase(", " + row.when, .itemDetail)
                    }
                } mark: {
                    Dot(activityDot(row.mark))
                } trailing: {
                    ActivityShownValue(value: row.ending, role: .questionEnding)
                }
            }
        }
    }
}
