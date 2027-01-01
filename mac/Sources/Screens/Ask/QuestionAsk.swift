// A question drawn as its ask card, on any page that shows one: a chat, the
// board, a page of questions. A page keeps one keeper for the questions it
// draws, so each question's card, and the bodies made for it, last as long
// as the page does: a row that scrolls away and back keeps what was read
// whole. The host tells the card when the stream brings its question again,
// and picks the proof a yes needs from the keys the store and this
// Mac hold.

import Core
import LinkRecords
import SwiftUI

/// The cards of the questions one page draws, by the question's id. A page
/// keeps one in its state for as long as it is shown, and hands it to each
/// `QuestionAsk` it draws.
@MainActor final class QuestionAsks {
    /// A question's card, the views of its bodies, and what they were made
    /// for.
    struct Kept {
        let card: QuestionCard
        let bodies: [CardField: AnyView]
        /// The source the card is drawn from.
        let source: Source
        /// The card's body lines the gate let in on the page.
        let plugged: [PartLine]
    }

    private var kept: [QuestionId: Kept] = [:]

    /// Makes an empty keeper.
    init() {}

    /// The question's card with its bodies, as first made for it on this
    /// page. A card made for another source, or before the gate let in other
    /// bodies, is made again. The card answers through the source's runner;
    /// with none, on the reader, it offers no answer, and it and its bodies
    /// read through the source's client.
    func card(
        for question: Question, from source: Source, runner: ActRunner?, plugged: [PartLine],
        lines: [CardBodyLine] = ShellLines.cardBodies
    ) -> Kept {
        let bodyLines = plugged.filter { $0.kind == .cardBody }
        if let found = kept[question.id], found.source === source, found.plugged == bodyLines {
            return found
        }
        let bodies = cardBodies(
            for: question, source: source, plugged: bodyLines, lines: lines)
        let parts = bodies.mapValues(\.part)
        let card =
            if let runner {
                QuestionCard(question: question, runner: runner, clock: source.clock, parts: parts)
            } else {
                QuestionCard(
                    question: question, readingThrough: source.client, clock: source.clock,
                    parts: parts)
            }
        let made = Kept(
            card: card, bodies: bodies.mapValues(\.view), source: source, plugged: bodyLines)
        kept[question.id] = made
        return made
    }
}

/// A question on a page, drawn as its ask card from the page's keeper.
struct QuestionAsk: View {
    let question: Question
    /// The page's keeper of its questions' cards.
    let asks: QuestionAsks
    /// The parts the gate let in on the page. The card's bodies are those of
    /// the kind `cardBody`.
    let plugged: [PartLine]
    let context: ScreenContext
    /// The proof the table picked for the yes, when it needs one.
    @State private var pick: ProofPick?
    @Environment(\.needsYouPresses) private var needsYou

    var body: some View {
        let kept = self.kept
        AskCardView(
            card: kept.card,
            facts: AskFacts(
                maySend: context.state.maySend(
                    Calls.questionAnswer.row, offered: context.source.store.facts),
                pick: pick, zone: context.zone,
                stamps: accountStamps(
                    in: context.source.loader.state(
                        Calls.connectorList, ConnectorListParams()))),
            bodies: kept.bodies, remindTomorrow: remindTomorrow
        )
        .background {
            // Only for a question about an account: its mark is on the card.
            if namesAnAccount, context.memoryOffered.contains("connectors") {
                Color.clear.holdingRead(
                    Calls.connectorList, ConnectorListParams(), in: context.source.loader)
            }
        }
        // The page may hand the question again after the card was made, as a
        // row drawn again once it scrolls back, with what the stream brought
        // since.
        .onChange(of: question, initial: true) { _, newer in
            if kept.card.question != newer { kept.card.update(newer) }
        }
        .onAppear {
            // Only a picture's fixture says so: the fields are open for writing.
            if context.local["ask.changes_words"] == .bool(true) { kept.card.changeWords() }
        }
        // The service lists the proofs it takes again whenever the keys
        // enrolled change, so the pick is made again with them.
        .task(id: ProofsTaken(question: question.id, accepts: kept.card.accepts)) {
            let accepts = kept.card.accepts
            guard !accepts.isEmpty, let acts = context.acts else {
                pick = nil
                return
            }
            pick = await acts.pick(accepts: accepts)
        }
    }

    /// Puts the question off. Nil where it can't be.
    private var remindTomorrow: (() -> Void)? {
        guard let needsYou, needsYou.later?.state.isAtAnEnd == true,
            let entry = context.source.store.attention.first(where: { $0.question == question.id }),
            canBePutOff(entry, now: context.now(), zone: context.zone)
        else { return nil }
        return { Task { await needsYou.putOff(entry, now: context.now(), zone: context.zone) } }
    }

    private var namesAnAccount: Bool { kept.card.changes.contains { $0.account != nil } }

    private var kept: QuestionAsks.Kept {
        asks.card(for: question, from: context.source, runner: context.acts, plugged: plugged)
    }
}

/// What the proof of a yes is picked for.
private struct ProofsTaken: Hashable {
    let question: QuestionId
    let accepts: [ProofKind]
}
