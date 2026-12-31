// What is shown of a comment while a helper works on it: what it did so far,
// what its model thinks, and how long it has worked.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The work on one comment, on its card and in the chat alike. Only this view
/// reads the work, so a new piece of it draws neither again.
struct CommentWorking: View {
    let comment: CommentId
    let context: ScreenContext

    var body: some View {
        // None is known while the comment waits for its turn.
        let work = context.source.store.commentWork[comment]
        VStack(alignment: .leading, spacing: Space.inControl) {
            if let work {
                ForEach(work.steps.indices, id: \.self) { index in
                    if let did = CommentWords.did(work.steps[index]) { NoteLine(did) }
                }
                if let thinking = work.thinking, !thinking.text.text.isEmpty {
                    ThoughtSoFarView(thinking: thinking, linesInView: 3)
                }
            }
            WorkingFor(since: work?.since, now: context.now)
        }
    }
}

/// "Working on it", and for how long once that is known.
private struct WorkingFor: View {
    let since: Time?
    let now: @MainActor () -> Date

    var body: some View {
        if let since {
            TimelineView(.periodic(from: .distantPast, by: 1)) { _ in
                let seconds = Int(now().timeIntervalSince(since.date).rounded(.down))
                HStack(spacing: Space.related) {
                    NoteLine(CommentWords.working)
                    NoteLine(WorkingWords.elapsed(seconds: seconds)).monospacedDigit()
                }
                .accessibilityElement(children: .combine)
            }
        } else {
            NoteLine(CommentWords.working)
        }
    }
}

/// A quiet line, on the ground it stands on.
private struct NoteLine: View {
    let words: AppWords
    @Environment(\.ground) private var ground

    init(_ words: AppWords) {
        self.words = words
    }

    var body: some View {
        Phrase(words, TextRole.note.on(ground))
    }
}
