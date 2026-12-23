// The sheet of a model's test: how many of the questions it looked up, didn't
// know and made up, then each question, the made-up answers first. A question
// opens to what the model said and the right answer.

import Core
import Design
import SwiftUI
import Words

/// The results of a model's test.
struct LocalModelTestSheet: View {
    let results: LocalModelTestResults
    let testAgain: () -> Void
    let close: () -> Void

    var body: some View {
        PageSheet(cancel: LocalModelTestWords.done, action: close) {
            RecordTextView(results.name, role: .askTitle)
        } content: {
            VStack(alignment: .leading, spacing: Space.cards) {
                Phrase(results.about, .note)
                counts
                ScrollView { questions }.frame(height: Self.questionsHeight)
                Button(LocalModelTestWords.testAgain.text, action: testAgain)
                    .buttonStyle(.canvas(.line, height: .small))
                    .disabled(!results.mayTestAgain)
            }
        }
    }

    private var counts: some View {
        HStack(spacing: 0) {
            ForEach(results.counts.indices, id: \.self) { index in
                let count = results.counts[index]
                VStack(alignment: .leading, spacing: Space.inControl) {
                    Phrase(count.count, .askTitle)
                    Phrase(count.how, .itemDetail)
                }
                .padding(Space.inCard)
                .frame(maxWidth: .infinity, alignment: .leading)
                .overlay(alignment: .leading) {
                    if index > 0 { Rectangle().fill(Palette.line).frame(width: 1) }
                }
                .accessibilityElement(children: .combine)
            }
        }
        .background(RoundedRectangle(cornerRadius: Radius.card).fill(Palette.side))
    }

    private var questions: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(results.answers.indices, id: \.self) { index in
                // The first answer is the worst one, so it is open already.
                LocalModelTestQuestion(answer: results.answers[index], isOpen: index == 0)
            }
        }
    }

    private static let questionsHeight: CGFloat = 380
}

/// One question, which opens to what the model said and the right answer.
private struct LocalModelTestQuestion: View {
    let answer: LocalModelTestAnswer
    @State var isOpen: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                isOpen.toggle()
            } label: {
                HStack(spacing: Space.blocks) {
                    RecordTextView(answer.question, role: .pairValue)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if let how = answer.how { Phrase(how, .said) }
                    Chevron().rotationEffect(.degrees(isOpen ? 90 : 0))
                }
                .padding(.vertical, Space.blocks)
                .contentShape(Rectangle())
            }
            .buttonStyle(.press(.row))
            .accessibilityAddTraits(isOpen ? .isSelected : [])
            if isOpen {
                Grid(
                    alignment: .topLeading, horizontalSpacing: Space.blocks,
                    verticalSpacing: Space.related
                ) {
                    GridRow {
                        Phrase(LocalModelTestWords.itsAnswer, .itemDetail)
                        if let reply = answer.reply {
                            RecordTextView(reply, role: .pairValue)
                        } else {
                            Phrase(LocalModelTestWords.noAnswer, .pairName)
                        }
                    }
                    GridRow {
                        Phrase(LocalModelTestWords.rightAnswer, .itemDetail)
                        RecordTextView(answer.right, role: .pairValue)
                    }
                }
                .padding(.bottom, Space.blocks)
            }
        }
        .overlay(alignment: .top) { Rectangle().fill(Palette.line2).frame(height: 1) }
    }
}
