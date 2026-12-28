// The page of past questions, opened from the permissions. It holds
// `question.history` and reads more as the owner nears the list's end.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of past questions.
struct PastQuestionsScreen: View {
    let context: ScreenContext

    /// The route's view line.
    static let line = ViewLine(route: .questionHistory) { _, _, context in
        AnyView(PastQuestionsScreen(context: context).id(ObjectIdentifier(context.source)))
    }

    var body: some View {
        let params = QuestionHistoryParams()
        let loader = context.source.loader
        PlacePage(
            LookingBackWords.pastQuestionsTitle,
            back: {
                BackLink(SetPermissionsWords.title) {
                    context.navigation.openTop(.settings(.permissions))
                }
            },
            lead: { Phrase(LookingBackWords.pastQuestionsLead, .lead) }
        ) {
            switch loader.list(Calls.questionHistory, params) {
            case .notAsked, .loading:
                EmptyView()
            case .failed:
                CouldNotReadHere {
                    Task { await loader.tryAgain(Calls.questionHistory, params) }
                }
            case .loaded(let list):
                let state = pastQuestions(
                    list, store: context.source.store, now: context.now(), zone: context.zone)
                if state.thisWeek.isEmpty && state.earlier.isEmpty && state.more == .end {
                    Phrase(LookingBackWords.noQuestions, .note)
                }
                if !state.thisWeek.isEmpty {
                    PastQuestionsGroup(label: LookingBackWords.thisWeek, rows: state.thisWeek)
                }
                if !state.earlier.isEmpty {
                    PastQuestionsGroup(label: LookingBackWords.earlier, rows: state.earlier)
                }
                PastQuestionsEnd(more: state.more) {
                    Task { await loader.readMore(Calls.questionHistory, params) }
                }
            }
        }
        .holdingList(Calls.questionHistory, params, in: loader)
    }
}

/// One group of past questions: its label and its rows.
private struct PastQuestionsGroup: View {
    let label: AppWords
    let rows: [PastQuestionRow]

    var body: some View {
        RowGroup(label) {
            ForEach(rows) { row in
                ListRow {
                    QuestionHeadingView(heading: row.title, role: .itemTitle, inRow: true)
                } detail: {
                    // A chat's name is often a whole sentence, so the day
                    // stands apart from it and is never cut.
                    HStack(spacing: Space.blocks) {
                        SubjectNameView(name: row.name, role: .itemDetail)
                            .lineLimit(1).truncationMode(.tail)
                        Phrase(row.when, .itemDetail).fixedSize()
                    }
                } mark: {
                    Dot(row.unexpected ? .needs : .idle)
                } trailing: {
                    EndingView(value: row.ending, role: .questionEnding)
                }
            }
        }
    }
}

/// A value in the app's words, or one this app does not know as its own
/// text in mono.
private struct EndingView: View {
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
private struct PastQuestionsEnd: View {
    let more: MorePages
    let readMore: @MainActor () -> Void

    var body: some View {
        switch more {
        case .end, .loading:
            EmptyView()
        case .ready:
            Spacer(minLength: 0).frame(height: 1).onAppear(perform: readMore)
        case .failed:
            CouldNotReadHere(tryAgain: readMore)
        }
    }
}
