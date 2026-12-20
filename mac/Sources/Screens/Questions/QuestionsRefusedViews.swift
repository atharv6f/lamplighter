// Refused steps as a chat draws them: Read only's box under a run's first
// refusal, as on "ChatReadOnly", a step whose question got no yes as not
// run, and a step refused for another reason on its own line. Every line names what the record says was touched, never
// what the model said it would do.

import Core
import Design
import LinkRecords
import SwiftUI

/// One refused step as a chat draws it.
struct QuestionsRefusedDrawn: View {
    let refused: QuestionsRefused

    var body: some View {
        switch refused {
        case .readOnly(let steps): QuestionsReadOnlyBox(steps: steps)
        case .inTheBox: EmptyView()
        case .notRun(let step):
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                Phrase(QuestionsRefusedWords.notRun, .stepAside)
                QuestionsRefusedTarget(step: step)
            }
        case .alone(let step): QuestionsRefusedLine(step: step)
        }
    }
}

/// The service's notice for Read only's refusals in one run, with what each
/// would have changed: the first few, then the rest on a press.
struct QuestionsReadOnlyBox: View {
    let steps: [StepItem]
    @State private var showsAll = false

    var body: some View {
        let shown = showsAll ? steps : Array(steps.prefix(questionsReadOnlyShownFirst))
        let others = steps.count - shown.count
        VStack(alignment: .leading, spacing: Space.related) {
            Notice(QuestionsRefusedWords.readOnly(steps.count))
            VStack(alignment: .leading, spacing: Space.inControl) {
                ForEach(shown, id: \.id) { QuestionsRefusedTarget(step: $0) }
                if others > 0 {
                    TextLink(QuestionsRefusedWords.showOthers(others)) { showsAll = true }
                }
            }
            .padding(.leading, Space.inCard)
        }
    }
}

/// A step refused by a rule or a no: what it touched and the rule's reason,
/// in the harness's own words.
struct QuestionsRefusedLine: View {
    let step: StepItem

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            HStack(alignment: .firstTextBaseline, spacing: Space.related) {
                Phrase(QuestionsRefusedWords.refused, .stepAside)
                QuestionsRefusedTarget(step: step)
            }
            MarkedTextView(step.ruleReason, role: .stepAside, outsideLabel: ShellWords.fromOutside)
        }
    }
}

/// What a refused step would have touched, or its tool's plain name when
/// the record names nothing. The tool's name from the code is for Developer
/// pages only.
struct QuestionsRefusedTarget: View {
    let step: StepItem

    var body: some View {
        if let target = step.target {
            MarkedTextView(
                inRow: target, role: .step, outsideLabel: ShellWords.fromOutside)
        } else {
            HStack(spacing: Space.related) {
                Phrase(QuestionsRefusedWords.tool, .stepAside)
                switch ToolNames.name(step.tool) {
                case .words(let words): Phrase(words, .step)
                case .named(let name): RecordTextView(name, role: .step)
                }
            }
        }
    }
}
