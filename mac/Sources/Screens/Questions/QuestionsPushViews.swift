// A push's body on its question's card, as the canvas draws it on
// "ChatCode": the changed files, each one that can run code marked, a rule,
// then the change line by line. While only its start is on the card, a line
// under it says how much is shown, beside "See all of it", which reads the
// rest of this question's own change onto the card.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

extension QuestionsViews {
    /// The body of a push's question, on a chat's card.
    @MainActor static let pushBody = CardBodyLine(
        line: QuestionsRoutes.chatPushBody, field: .change
    ) { question, context in
        let body = QuestionsPushBody(question: question, client: context.source.client)
        return CardBody(part: body, view: AnyView(QuestionsPushBodyView(push: body)))
    }
}

/// The push's body, drawn from its core part.
struct QuestionsPushBodyView: View {
    let push: QuestionsPushBody

    var body: some View {
        QuestionsPushDrawn(
            files: push.files, change: push.change, isReading: push.isReading,
            cannotReadWhole: push.cannotReadWhole
        ) {
            Task { await push.seeAllOfIt() }
        }
    }
}

/// The push's body from plain values, so the gallery can draw each state.
struct QuestionsPushDrawn: View {
    let files: [ChangedFile]
    let change: MarkedText?
    let isReading: Bool
    let cannotReadWhole: Bool
    let seeAll: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            ForEach(files.indices, id: \.self) { index in
                QuestionsChangedFileRow(file: files[index])
            }
            if let change { changeLines(change) }
        }
    }

    /// A rule, the change line by line, and under a change that is cut, the
    /// line that says how much is shown.
    @ViewBuilder
    private func changeLines(_ change: MarkedText) -> some View {
        Rectangle()
            .fill(Palette.line2)
            .frame(height: 1)
            .padding(.top, 6)
            .padding(.bottom, 4)
        ForEach(Array(questionsChangeLines(change).enumerated()), id: \.offset) { _, line in
            ChangeLine(changeKind(line.kind)) {
                Text(RecordTextView.drawn(line.pieces))
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        if change.cut {
            foot(questionsChangeLineCount(change))
        }
    }

    /// Under a change that is cut: how much is shown, and the control that
    /// reads the rest, or why it cannot be read.
    @ViewBuilder
    private func foot(_ lines: Int) -> some View {
        FlowRow(spacing: 14) {
            Phrase(QuestionsPushWords.startShown(lines: lines), .groupNote)
            if cannotReadWhole {
                Phrase(QuestionsPushWords.cannotRead, .groupNote)
            } else if isReading {
                Phrase(QuestionsPushWords.reading, .groupNote)
            } else {
                TextLink(QuestionsPushWords.seeAll, action: seeAll)
            }
        }
        .padding(.top, 4)
    }

    private func changeKind(_ kind: QuestionsChangeLineKind) -> ChangeKind {
        switch kind {
        case .added: .added
        case .removed: .removed
        case .kept: .kept
        case .head: .hunk
        }
    }
}

/// One changed file: its path, its marks, what happens to it, and the lines
/// it adds and removes, or its size when it is not text.
private struct QuestionsChangedFileRow: View {
    let file: ChangedFile

    // On one line when the path and its marks fit; otherwise the marks go
    // under the path, so a long path is never broken at a slash.
    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: 14) {
                path.frame(maxWidth: .infinity, alignment: .leading)
                marks
            }
            VStack(alignment: .leading, spacing: 4) {
                path
                HStack(alignment: .firstTextBaseline, spacing: 14) { marks }
                    .frame(maxWidth: .infinity, alignment: .trailing)
            }
        }
    }

    private var path: some View {
        RecordTextView(RecordText(file.path, look: .mono), role: .exact)
    }

    @ViewBuilder private var marks: some View {
        if file.canRunCode {
            QuestionsFileMark(words: QuestionsPushWords.canRunCode)
        }
        if file.changesHowShown {
            QuestionsFileMark(words: QuestionsPushWords.changesHowShown)
        }
        if let status = QuestionsPushWords.status(file.status) {
            QuestionsShownValue(value: status)
        }
        Text(verbatim: counts.text)
            .textStyle(.mono(.size13, line: .line20))
            .foregroundStyle(Palette.ink3)
            .fixedSize()
    }

    private var counts: AppWords {
        guard let added = file.added, let removed = file.removed else {
            return QuestionsPushWords.notText(bytes: file.bytes)
        }
        return QuestionsPushWords.lineCounts(added: added, removed: removed)
    }
}

/// A mark beside a file, in amber, as the canvas draws "can run code".
private struct QuestionsFileMark: View {
    let words: AppWords

    var body: some View {
        Text(verbatim: words.text)
            .textStyle(.ui(.size12Half, .medium, line: .line18))
            .foregroundStyle(Palette.amberInk)
            .padding(.vertical, 1)
            .padding(.horizontal, 8)
            .background(Capsule().fill(Palette.amberBg))
            .fixedSize()
    }
}

/// What happens to a file in the quiet ink: the app's words, or a value
/// this app does not know as its own text.
private struct QuestionsShownValue: View {
    let value: ShownValue

    var body: some View {
        switch value {
        case .words(let words): Phrase(words, .groupNote).fixedSize()
        case .notKnown(let text): RecordTextView(text, role: .groupNote).fixedSize()
        }
    }
}
