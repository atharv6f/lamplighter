// "Try again" under the newest answer: its message is sent once more as it
// was, to be answered in another way. The answer before becomes an earlier
// version of the chat, as when the owner changes a message, and what the chat
// itself is set to stays as it is.

import LinkRecords
import Observation
import Words

/// Another way to have a message answered.
public enum AnswerWay: Sendable, Hashable {
    /// With this much thinking, one step more than before.
    case longer(Thinking)
    /// In fewer words.
    case shorter
    /// With the reasons, and what the words mean.
    case explained
    /// By this model, by its name in the settings.
    case by(String)
}

/// What an answer sends to a paid model that has only been on this Mac so
/// far. The owner says yes to it first.
public struct AnswerSendsOut: Sendable, Equatable {
    /// The model, and whom it is sent to.
    public let paid: PaidModel
    /// Whether that is the whole chat.
    public let isWholeChat: Bool
    /// The things the message links that go too. Nil when none do.
    public let linked: JobsLine?
}

/// How the answer that is tried again came about.
struct AnswerBefore {
    let thinking: Thinking?
    let answers: AnswerStyle
    /// The model that gave it, when that isn't the one the chat uses now.
    let model: String?
    /// One step more than it thought. Nil when its model has none.
    let longer: Thinking?
}

/// "Try again" under one answer, while its menu is open.
@MainActor @Observable public final class AnswerAgain {
    /// The run whose answer it is.
    public let run: RunId
    /// The message as it was sent, which goes again.
    let message: MessageEdit
    /// The ways to choose from, in the menu's order, but for another model.
    public let ways: [AnswerWay]
    /// The models to pick from, the one that answered marked. Nil when it is
    /// the only one.
    public let models: ModelPickList?
    /// Whether the menu shows the models to pick one from.
    public var picksModel = false
    /// What waits for the owner's yes, since it sends out more than before.
    public private(set) var asked: (way: AnswerWay, sends: AnswerSendsOut)?

    private let before: AnswerBefore

    init(run: RunId, message: MessageEdit, before: AnswerBefore, models: ModelPickList? = nil) {
        self.run = run
        self.message = message
        self.before = before
        self.models = models
        let longer = before.longer.map { [AnswerWay.longer($0)] } ?? []
        ways = longer + [.shorter, .explained]
    }

    /// What was changed since the message, which can be undone with it.
    public var since: ChangesSince? { message.since }
    /// Why the service did not take it.
    public var refusal: MarkedText? { message.refusal }
    /// Whether it is on its way.
    public var isSending: Bool { message.isSending }

    /// How the message is to be answered. Whatever the way leaves alone is as
    /// it was for the answer before, so "Shorter" after "Think longer" keeps
    /// thinking longer.
    func once(_ way: AnswerWay) -> AnswerOnce {
        switch way {
        case .longer(let thinking):
            AnswerOnce(model: before.model, thinking: thinking, answers: before.answers)
        case .shorter:
            AnswerOnce(model: before.model, thinking: before.thinking, answers: .short)
        case .explained:
            AnswerOnce(model: before.model, thinking: before.thinking, answers: .explain)
        case .by(let model):
            // Another model has other levels, so it thinks as the chat is set.
            AnswerOnce(model: model, answers: before.answers)
        }
    }

    /// The owner is asked before this goes.
    func ask(_ way: AnswerWay, sends: AnswerSendsOut) {
        asked = (way, sends)
    }

    /// The owner said no to what was asked: the ways are there again.
    public func takeBack() {
        asked = nil
    }
}

extension Source {
    /// Whether the service can answer a chat in another way than it is set to,
    /// and the models it has are known.
    public var answersInOtherWays: Bool {
        store.facts?.offers("chat_model") == true && loader.modelSources?.models.main != nil
    }
}

extension ModelSources {
    /// The models that can answer again, with the one that answered marked. Nil when there is no other.
    func others(
        than answered: AnswerBefore, in session: Session, mostUsed: [String]
    ) -> ModelPickList? {
        guard let gave = answered.model ?? used(by: session).models.main else { return nil }
        let all = answerModels(chosen: gave, mostUsed: mostUsed, self)
        // One the settings don't have yet would have to be added first, so
        // only those they have are here, and nothing is searched.
        let groups = all.groups.compactMap { group -> ModelPickGroup? in
            let rows = group.rows.filter { if case .named = $0.pick { true } else { false } }
            return rows.isEmpty ? nil : ModelPickGroup(title: group.title, rows: rows)
        }
        let list = ModelPickList(groups: groups, isLong: false)
        return list.groups.reduce(0) { $0 + $1.rows.count } > 1 ? list : nil
    }

    /// How a run came to its answer, for a chat that uses these models.
    func before(_ run: Run, in session: Session) -> AnswerBefore {
        let used = used(by: session).models.main
        let gave = whoGave(run) ?? used
        let levels = models.models.first { $0.name == gave }?.thinking ?? []
        let thinking = run.thinking ?? thinkingUsed(session.thinking, by: levels)
        return AnswerBefore(
            thinking: run.thinking, answers: run.answers, model: gave == used ? nil : gave,
            longer: Thinking.known.drop { $0 != thinking }.dropFirst().first(where: levels.contains)
        )
    }

    /// The model asked for the run's answer, by its name in the settings. Nil
    /// when another took over from it, or the settings no longer name it.
    private func whoGave(_ run: Run) -> String? {
        guard let totals = run.totals, totals.tookOver == nil, !totals.movedUp else { return nil }
        return totals.models.first { name in models.models.contains { $0.name == name } }
    }
}

/// The message whose answer can be tried again under this run's line: that of
/// the chat's newest run, once it gave an answer. Nil for a run that a second
/// message joined, since only the first would be sent again.
func messageToTryAgain(
    _ line: RunLine, in session: Session, items: [Item], changeable: Set<ItemId>
) -> ItemId? {
    guard line.run == session.run, session.state == .idle, line.reply != nil else { return nil }
    let messages = items.compactMap { item -> ItemId? in
        guard case .message(let message) = item, message.run == line.run else { return nil }
        return message.id
    }
    guard messages.count == 1, let message = messages.first, changeable.contains(message) else {
        return nil
    }
    return message
}

/// The words of "Try again" under an answer.
public enum AnswerAgainWords {
    /// The press, which opens the menu.
    public static let tryAgain: AppWords = "Try again"
    /// One step more thinking.
    public static let longer: AppWords = "Think longer"
    /// In fewer words.
    public static let shorter: AppWords = "Shorter"
    /// With the reasons.
    public static let explained: AppWords = "Explain it"
    /// Opens the list of models.
    public static let anotherModel: AppWords = "With another model"

    /// What a way is called in the menu.
    public static func way(_ way: AnswerWay) -> AppWords {
        switch way {
        case .longer: longer
        case .shorter: shorter
        case .explained: explained
        case .by: anotherModel
        }
    }
}
