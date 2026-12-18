// The steps a chat hands on to the questions area: the box under a step
// that read outside text, "ChatOutside", and a refused step, "ChatReadOnly"
// for Read only's refusals. Each draws only the steps that are its own, and
// nothing for any other item.

import Core
import LinkRecords
import SwiftUI

extension QuestionsViews {
    /// The box under a step that read outside text.
    @MainActor static let chatOutside = PartViewLine(line: QuestionsRoutes.chatOutside) {
        context in AnyView(QuestionsChatOutside(context: context))
    }

    /// A refused step.
    @MainActor static let chatRefused = PartViewLine(line: QuestionsRoutes.chatRefused) {
        context in AnyView(QuestionsChatRefused(context: context))
    }
}

/// The box under the chat's step that read outside text. The step's own
/// result, read with `run.step` where the service lists it, gives the count
/// of characters a reader cannot see.
struct QuestionsChatOutside: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item
    @Environment(\.chatPart) private var chat

    var body: some View {
        if let step = item.flatMap(questionsReadOutside), let chat {
            let read = RunStepParams(session: chat.session, step: step.id)
            let drawn = QuestionsOutsideDrawn(
                note: questionsOutsideNote(step, result: result(of: read)),
                seeSpelledOut: spelledOut(.runStep(chat.session, step.run, step.id)))
            if readsSteps {
                drawn.holdingRead(Calls.runStep, read, in: context.source.loader)
            } else {
                drawn
            }
        }
    }

    /// Whether the service lists the read of one step.
    private var readsSteps: Bool {
        context.source.store.facts?.offers(Calls.runStep.row.capability) ?? false
    }

    /// Opens the step's own page, where its text is spelled out, when the
    /// gate opens it.
    private func spelledOut(_ route: Route) -> (() -> Void)? {
        guard context.opens(route) else { return nil }
        return { context.navigation.open(route) }
    }

    private func result(of read: RunStepParams) -> MarkedText? {
        guard case .loaded(let answer) = context.source.loader.state(Calls.runStep, read)
        else { return nil }
        return answer.result
    }
}

/// The chat's refused step, from the chat's items: Read only's box under the
/// run's first refusal, nothing for its later ones, or a line of its own.
struct QuestionsChatRefused: View {
    let context: ScreenContext
    @Environment(\.chatItem) private var item
    @Environment(\.chatPart) private var chat

    var body: some View {
        if case .step(let step) = item, let chat,
            let refused = questionsRefused(step, in: items(of: chat.session))
        {
            QuestionsRefusedDrawn(refused: refused)
        }
    }

    private func items(of session: SessionId) -> [Item] {
        context.source.store.timelines[session]?.items ?? []
    }
}
