// The card of a question only the owner can answer: the question, its ready
// answers as numbered rows, and a last row for words of their own. A press on a
// row sends it. Where several may be right a press marks the row, and "Send" sends
// all that are marked with what was typed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What only the owner knows, with its ready answers.
struct ChoiceCard: View {
    let choice: ChoiceItem
    /// The owner's answer. None on the reader, which can't send one.
    let answer: ChoiceAnswer?
    let later: LaterPress

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            HStack(alignment: .firstTextBaseline, spacing: Space.inCard) {
                MarkedTextView(
                    choice.question, role: .partTitle, outsideLabel: ShellWords.fromOutside
                )
                .frame(maxWidth: .infinity, alignment: .leading)
                if let number = choiceNumber(choice) { Phrase(number, .choiceNumber) }
            }
            LinedRows {
                ForEach(Array(choice.answers.enumerated()), id: \.offset) { place, words in
                    ChoiceRow(
                        number: place + 1, words: words, isMarked: isMarked(place),
                        press: { Task { await answer?.press(place) } })
                }
                if let answer { OwnAnswerRow(answer: answer) }
            }
            .disabled(answer == nil)
            FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                later
                Button(QuestionsChoiceWords.skip.text) { Task { await answer?.skip() } }
                    .buttonStyle(.canvas(.soft, height: .small))
                    .disabled(answer == nil)
                if let answer, answer.takesSeveral || answer.canSend {
                    Button(QuestionsChoiceWords.send.text) { Task { await answer.send() } }
                        .buttonStyle(.canvas(.ink, height: .small))
                        .disabled(!answer.canSend)
                }
            }
        }
        .askCardFace()
    }

    /// Nil where one press answers, so no row reads as one that can be marked.
    private func isMarked(_ place: Int) -> Bool? {
        guard let answer, answer.takesSeveral else { return nil }
        return answer.marked.contains(place)
    }
}

/// Rows with a rule over each, the first too, as under a title.
private struct LinedRows<Rows: View>: View {
    @ViewBuilder let rows: Rows

    var body: some View {
        Group(subviews: rows) { rows in
            VStack(alignment: .leading, spacing: 0) {
                ForEach(rows) { row in
                    Rectangle().fill(Palette.line).frame(height: 1)
                    row.padding(.vertical, Space.inControl)
                }
            }
        }
    }
}

/// One ready answer.
private struct ChoiceRow: View {
    let number: Int
    let words: MarkedText
    let isMarked: Bool?
    let press: () -> Void
    @Environment(\.isEnabled) private var isEnabled
    @State private var hovering = false

    var body: some View {
        Button(action: press) {
            HStack(spacing: Space.blocks) {
                ChoiceMark(isLit: isMarked ?? (isEnabled && hovering)) {
                    if isMarked == true {
                        IconView(.check, size: .size13)
                    } else {
                        Text(verbatim: countWords(number).text).textStyle(.small.semibold)
                    }
                }
                MarkedTextView(
                    inRow: words, role: .choiceAnswer, outsideLabel: ShellWords.fromOutside
                )
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(Space.related)
            .background(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(isMarked == true ? Palette.ownTile : .clear)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .onHover { hovering = $0 }
        .accessibilityAddTraits(isMarked == true ? .isSelected : [])
    }
}

/// The field for an answer that is none of the ready ones.
private struct OwnAnswerRow: View {
    @Bindable var answer: ChoiceAnswer
    @FocusState private var hasKeyboard: Bool

    var body: some View {
        let empty =
            answer.takesSeveral
            ? QuestionsChoiceWords.anythingElse : QuestionsChoiceWords.typeYourOwn
        HStack(spacing: Space.blocks) {
            ChoiceMark(isLit: hasKeyboard) { IconView(.edit, size: .size13) }
            TextField(text: $answer.typed, prompt: Text(verbatim: "")) {
                Text(verbatim: empty.text)
            }
            .textFieldStyle(.plain)
            .role(.choiceAnswer)
            .focused($hasKeyboard)
            .overlay(alignment: .leading) {
                if answer.typed.isEmpty {
                    Phrase(empty, .choiceEmpty)
                        .lineLimit(1)
                        .allowsHitTesting(false)
                        .accessibilityHidden(true)
                }
            }
            .onSubmit { Task { await answer.send() } }
        }
        .padding(Space.related)
        .contentShape(Rectangle())
        .onTapGesture { hasKeyboard = true }
    }
}

/// The number, the tick or the pencil in front of an answer.
private struct ChoiceMark<Mark: View>: View {
    let isLit: Bool
    @ViewBuilder let mark: Mark

    var body: some View {
        mark
            .foregroundStyle(isLit ? Palette.white : Palette.ink2)
            .frame(width: 26, height: 26)
            .background(
                RoundedRectangle(cornerRadius: Radius.small)
                    .fill(isLit ? Palette.teal : Palette.fill)
            )
            .accessibilityHidden(true)
    }
}

extension TextRole {
    /// "1 of 2", beside a question.
    static let choiceNumber = TextRole(.small.semibold, Palette.ink3, oneLine: true)
    /// A ready answer, and what the owner types under them.
    static let choiceAnswer = TextRole(.reading, Palette.ink)
    /// In the field while nothing is typed.
    static let choiceEmpty = TextRole(.reading, Palette.ink3)
}
