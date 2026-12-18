// A page's keeper of its questions' cards: a question keeps its card and the
// bodies made for it while the page lasts, a card is made again for another
// source or other bodies, a body is made only where the gate let its line in,
// and the reader's card offers no answer.

import Core
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Screens

private let pushLine = PartLine(
    into: .chat, kind: .cardBody, screens: ["ChatMadeUp"], needs: "made_up")
private let startLine = PartLine(
    into: .chat, kind: .homeStart, screens: ["ChatMadeUp"], needs: "made_up")

/// A body's part that is always whole.
@MainActor private final class MadeUpPart: CardPart {
    var isWhole = true
    var cannotReadWhole = false
    func recordChanged(to question: Question) {}
}

/// The body lines of a made-up area, counting the bodies they make.
@MainActor private final class BodiesMade {
    var count = 0
    var lines: [CardBodyLine] {
        [
            CardBodyLine(line: pushLine, field: .change) { _, _ in
                self.count += 1
                return CardBody(part: MadeUpPart(), view: AnyView(EmptyView()))
            }
        ]
    }
}

private let change: Json = .object([
    "text": .string("+made-up line\n"), "source": .string("model"), "unseen": .array([]),
    "cut": .bool(false),
])

private func pushQuestion(_ id: String = "made-up-question") -> Question {
    MadeUp.question(id, session: "made-up-session", with: ["change": change])
}

@MainActor private func source(_ role: LinkRole = .service) -> Source {
    Source(
        role: role, transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
        log: LogList(), appVersion: "made-up")
}

@MainActor private func runner(for source: Source) -> ActRunner {
    ActRunner(
        client: source.client, ids: CountingIds(), clock: source.clock, log: LogList(),
        presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
}

@MainActor @Test func aQuestionKeepsItsCardAndBodiesWhileThePageLasts() {
    let asks = QuestionAsks()
    let made = BodiesMade()
    let main = source()
    let acts = runner(for: main)
    let first = asks.card(
        for: pushQuestion(), from: main, runner: acts, plugged: [pushLine], lines: made.lines)
    let again = asks.card(
        for: pushQuestion(), from: main, runner: acts, plugged: [pushLine], lines: made.lines)
    #expect(first.card === again.card)
    #expect(made.count == 1)
    #expect(first.card.answer != nil)
    // Another question on the page has a card of its own.
    let other = asks.card(
        for: pushQuestion("made-up-other"), from: main, runner: acts, plugged: [pushLine],
        lines: made.lines)
    #expect(other.card !== first.card)
}

@MainActor @Test func aCardIsMadeAgainForAnotherSourceOrOtherBodies() {
    let asks = QuestionAsks()
    let made = BodiesMade()
    let main = source()
    let first = asks.card(
        for: pushQuestion(), from: main, runner: runner(for: main), plugged: [pushLine],
        lines: made.lines)
    let reader = source(.reader)
    let onTheReader = asks.card(
        for: pushQuestion(), from: reader, runner: nil, plugged: [pushLine], lines: made.lines)
    #expect(onTheReader.card !== first.card)
    #expect(onTheReader.card.answer == nil, "the reader's card offers no answer")
    let unplugged = asks.card(
        for: pushQuestion(), from: reader, runner: nil, plugged: [], lines: made.lines)
    #expect(unplugged.card !== onTheReader.card)
}

@MainActor @Test func aBodyIsMadeOnlyWhereTheGateLetItsLineIn() {
    let asks = QuestionAsks()
    let made = BodiesMade()
    let main = source()
    // A part of another kind plugged in is no body.
    let kept = asks.card(
        for: pushQuestion(), from: main, runner: runner(for: main), plugged: [startLine],
        lines: made.lines)
    #expect(kept.bodies.isEmpty)
    #expect(kept.card.fieldsNotShown == [.change])
    #expect(made.count == 0)
    let plugged = asks.card(
        for: pushQuestion("made-up-other"), from: main, runner: runner(for: main),
        plugged: [pushLine, startLine], lines: made.lines)
    #expect(Set(plugged.bodies.keys) == [.change])
    #expect(plugged.card.fieldsNotShown.isEmpty)
}
