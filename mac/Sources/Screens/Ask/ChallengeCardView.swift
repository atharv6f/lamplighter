// A challenge from the service, drawn as the canvas's ask card in the page,
// where the owner pressed: every line of its statement whole, why a strong
// one needs more, when it runs out, and "Confirm" and "Cancel". The
// confirming control takes a press only as the core's card allows, and the
// card tells it when it appears, moves or comes to the front or goes
// behind.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A control's challenge, in its card.
struct ChallengeCardView: View {
    let card: ChallengeCard
    /// The state of the act the challenge belongs to.
    let state: ActState
    let zone: DrawingZone
    let confirm: @MainActor () -> Void
    let cancel: @MainActor () -> Void
    /// The words of the cancelling control: the canvas's own where it draws
    /// one, such as "Back to the form".
    var cancelWords = ChallengeWords.cancel
    /// Whether the card's own window is in front.
    @Environment(\.appearsActive) private var appearsActive

    var body: some View {
        let control = card.confirming(state)
        let lines = Array(card.lines.enumerated())
        AskCard {
            if let first = lines.first {
                line(first.element, at: first.offset, role: .askTitle)
            }
        } exact: {
            ForEach(Array(lines.dropFirst()), id: \.offset) { index, text in
                line(text, at: index, role: .askWhy)
            }
        } why: {
            if let why = ChallengeWords.why(card.challenge) {
                Phrase(why, .askWhy)
            }
            Phrase(ChallengeWords.runsOut(card.challenge, in: zone), .askWhy)
        } actions: {
            VStack(alignment: .leading, spacing: Space.blocks) {
                // At the card's bottom right, the confirmation last.
                FlowRow(spacing: Space.blocks, packedTo: .trailing) {
                    ActButton(cancelWords, kind: .line, height: .small, state: .ready) {
                        cancel()
                    }
                    .disabled(!isConfirming)
                    ActButton(
                        ChallengeWords.confirm(card.challenge), kind: .ink, height: .small,
                        state: isConfirming ? .ready : .sending
                    ) {
                        guard control == .enabled else { return }
                        confirm()
                    }
                    .disabled(control != .enabled)
                }
                if let why = ChallengeWords.why(control) {
                    Phrase(why, .note)
                }
            }
        }
        .onAppear { card.armed.appeared() }
        .onDisappear { card.armed.gone() }
        .onGeometryChange(for: CGRect.self) {
            $0.frame(in: .global)
        } action: { _ in
            card.armed.moved()
        }
        // The card's own window: one behind another draws the card off, and
        // coming to the front arms it a second later.
        .onChange(of: appearsActive, initial: true) { _, inFront in
            inFront ? card.armed.windowCameToFront() : card.armed.windowWentBehind()
        }
    }

    /// Whether the act waits on this card's challenge, so it can be cancelled.
    private var isConfirming: Bool {
        state == .confirming(card.challenge)
    }

    /// One line of the statement, and the control that reads the rest of a
    /// cut one.
    @ViewBuilder
    private func line(_ text: MarkedText, at index: Int, role: TextRole) -> some View {
        MarkedTextView(text, role: role, outsideLabel: ShellWords.fromOutside)
        if text.cut {
            FlowRow(spacing: Space.inCard) {
                Phrase(QuestionWords.restNotShown, .note)
                TextLink(QuestionWords.showAll) {
                    Task { await card.showWhole(line: index) }
                }
            }
        }
    }
}
