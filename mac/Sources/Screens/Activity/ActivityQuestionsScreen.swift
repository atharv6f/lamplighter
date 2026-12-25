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
                BackLink(SetPermissionsWords.title) {
                    context.navigation.openTop(.settings(.permissions))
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
                    QuestionHeadingView(heading: row.title, role: .itemTitle, inRow: true)
                } detail: {
                    // A chat's name is often a whole sentence, so the day
                    // stands apart from it and is never cut.
                    HStack(spacing: Space.blocks) {
                        ActivityNameView(name: row.name, role: .itemDetail)
                            .lineLimit(1).truncationMode(.tail)
                        Phrase(row.when, .itemDetail).fixedSize()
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

/// A value in the app's words, or one this app does not know as its own
/// text in mono.
private struct ActivityShownValue: View {
    let value: ShownValue
    let role: TextRole

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, role)
        case .notKnown(let text): RecordTextView(text, role: role)
        }
    }
}

/// The end of a list read a page at a time: it reads the next page when the
/// owner comes near it, and says when that failed.
private struct ActivityListEnd: View {
    let more: MorePages
    let readMore: @MainActor () -> Void

    var body: some View {
        switch more {
        case .end, .loading:
            EmptyView()
        case .ready:
            Spacer(minLength: 0).frame(height: 1).onAppear(perform: readMore)
        case .failed:
            ActivityCouldNotRead(tryAgain: readMore)
        }
    }
}
