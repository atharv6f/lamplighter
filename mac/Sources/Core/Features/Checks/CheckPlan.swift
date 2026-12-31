// A check as the card that asks for it says it: one sentence, whose words the
// owner presses to change them, and a few lines under it. The service writes the
// sentence from what the check's looks will do. A changed word goes as a message
// of the owner's, so there is one way to change a check and the chat holds it.

import Foundation
import LinkRecords
import Words

/// A few words of a check that the owner can press.
public struct CheckWord: Sendable, Equatable {
    /// The words.
    public let text: RecordText
    /// What part of the check they show.
    let field: WatchField
    /// The address behind the name of a sender or a page.
    public let address: RecordText?
    /// The topic they are about, for the time of one that has a line of its own.
    let topic: String?
    private let raw: String

    /// The words of a piece, or nil for the words between. Nil too when they hold a
    /// character that can't be seen, since the owner's message would repeat it.
    init?(_ piece: WatchPiece, topic: String? = nil) {
        guard let field = piece.field, piece.text.unseen.isEmpty else { return nil }
        self.field = field
        self.topic = topic
        raw = piece.text.text
        text = RecordText(piece.text.text)
        address = piece.address.map { RecordText($0, look: .mono) }
    }

    /// The owner's message that asks for other words in the place of these. Nil
    /// while they wrote nothing, or the same again.
    public func message(asking words: String) -> String? {
        let asked = words.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !asked.isEmpty, asked != raw else { return nil }
        let change = "nstead of " + raw + ": " + asked
        if field == .atNight { return "At night, i" + change }
        if let topic { return "For " + topic + ", i" + change }
        return "I" + change
    }
}

/// A part of the sentence that no line break may split from the next.
public enum CheckSentencePart: Sendable, Equatable {
    /// A word between.
    case plain(RecordText)
    /// Words the owner can press.
    case word(CheckWord)
}

/// A line under the sentence.
public struct CheckPlanRow: Sendable, Equatable {
    /// What it is about, in the service's words or a model's.
    public let label: RecordText
    /// What holds for it.
    public let value: CheckSentencePart
}

/// What a check's card says.
public struct CheckPlan: Sendable, Equatable {
    /// What a change to a check does, over the sentence. Nil for a new one.
    public let title: JobsLine?
    /// The sentence. Each piece is what stands between two spaces: a line may
    /// break between two pieces and nowhere in one.
    public let sentence: [[CheckSentencePart]]
    /// The lines under it.
    public let rows: [CheckPlanRow]
    /// How often it would have told the owner last month, when that was looked up.
    public let lastMonth: AppWords?
    /// The word on the yes.
    public let yes: AppWords
}

/// What the card says of a check that a chat would set up or change. Nil for a job
/// that is none.
public func checkPlan(_ draft: JobDraft) -> CheckPlan? {
    guard let words = draft.watch else { return nil }
    return CheckPlan(
        title: draft.before.map { _ in checkChangeHeading(draft) },
        sentence: checkSentence(words.sentence),
        rows: words.rows.map { row in
            let topic = row.label.field == .tells ? row.label.text.text : nil
            return CheckPlanRow(
                label: RecordText(row.label.text.text),
                value: CheckWord(row.value, topic: topic).map { .word($0) }
                    ?? .plain(RecordText(row.value.text.text)))
        },
        lastMonth: words.lastMonth.map(CheckWords.wouldHaveTold), yes: checkYes(draft))
}

extension WatchWords {
    /// Whether every word of it is here.
    var isWhole: Bool {
        (sentence + rows.flatMap { [$0.label, $0.value] }).allSatisfy { !$0.text.cut }
    }
}

/// "Change The lease?"
func checkChangeHeading(_ draft: JobDraft) -> JobsLine {
    let name = JobsLine([.record(jobsName(draft.job))])
    return switch checkTurn(draft) {
    case .ends: JobsLine("End ") + name + "?"
    case .pauses: JobsLine("Pause ") + name + "?"
    case .turnsOn: JobsLine("Turn ") + name + " back on?"
    case nil: JobsLine("Change ") + name + "?"
    }
}

/// The word on the button that says yes to a check, or to a change of one.
func checkYes(_ draft: JobDraft) -> AppWords {
    guard draft.before != nil else { return CheckWords.start }
    return switch checkTurn(draft) {
    case .ends: CheckWords.end
    case .pauses: CheckWords.pause
    case .turnsOn: CheckWords.turnOn
    case nil: CheckWords.change
    }
}

/// What a change does to whether a check looks at all.
private enum CheckTurn {
    case ends, pauses, turnsOn
}

/// Nil for a change that leaves it on, or off, as it is.
private func checkTurn(_ draft: JobDraft) -> CheckTurn? {
    if draft.job.endedAt != nil, draft.before?.endedAt == nil { return .ends }
    guard draft.job.enabled != draft.before?.enabled else { return nil }
    return draft.job.enabled ? .turnsOn : .pauses
}

/// The sentence in pieces that stay on one line. A mark such as a comma comes
/// with no space before it, so it stays with the word it follows.
private func checkSentence(_ pieces: [WatchPiece]) -> [[CheckSentencePart]] {
    var sentence: [[CheckSentencePart]] = [[]]
    for piece in pieces {
        if let word = CheckWord(piece) {
            sentence[sentence.count - 1].append(.word(word))
            continue
        }
        let between = piece.text.text.split(separator: " ", omittingEmptySubsequences: false)
        for (place, word) in between.enumerated() {
            if place > 0 { sentence.append([]) }
            guard !word.isEmpty else { continue }
            sentence[sentence.count - 1].append(.plain(RecordText(String(word))))
        }
    }
    return sentence.filter { !$0.isEmpty }
}
