// What the owner answers on the card of a question only they can answer: one ready
// answer by a press, several marked and sent together where the question takes
// several, or words of their own.

import Foundation
import LinkRecords
import Observation
import Words

/// The answer to one question, until it is sent.
@MainActor @Observable public final class ChoiceAnswer {
    /// The question.
    public let choice: ChoiceItem
    /// What the owner types.
    public var typed = ""
    /// The places of the answers they marked.
    public private(set) var marked: Set<Int> = []
    @ObservationIgnored private weak var sends: ChatSends?

    /// The answer to the choice, which goes through the chat's `sends`.
    init(_ choice: ChoiceItem, sends: ChatSends) {
        self.choice = choice
        self.sends = sends
    }

    /// Whether several answers may be marked. A press then sends nothing yet.
    public var takesSeveral: Bool { choice.several == true }

    /// Whether there is anything to send but a press.
    public var canSend: Bool { !marked.isEmpty || !ownWords.isEmpty }

    /// The owner pressed the ready answer at this place.
    public func press(_ place: Int) async {
        guard choice.answers.indices.contains(place) else { return }
        guard takesSeveral else {
            await sends?.send(choice.answers[place].text, to: choice.id)
            return
        }
        if marked.remove(place) == nil { marked.insert(place) }
    }

    /// The owner sends what they marked and typed.
    public func send() async {
        guard canSend else { return }
        guard !marked.isEmpty else {
            await sends?.send(typed: ownWords, instead: choice.id)
            return
        }
        await sends?.send(
            picked: marked.sorted().map { choice.answers[$0].text }, typed: ownWords,
            to: choice.id)
    }

    /// The owner leaves it unanswered.
    public func skip() async {
        await sends?.send(QuestionsChoiceWords.skipped.text, to: choice.id)
    }

    private var ownWords: String { typed.trimmingCharacters(in: .whitespacesAndNewlines) }
}

/// "1 of 2", for one of several questions asked in a row. Nil for one alone.
public func choiceNumber(_ choice: ChoiceItem) -> AppWords? {
    guard let number = choice.number, let of = choice.of, of > 1 else { return nil }
    return countWords(number) + " of " + countWords(of)
}
