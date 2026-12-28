// What a chat, or one answer in it, made, read from and took, as the details
// beside the chat show it. The numbers are the service's own count,
// the same as the Usage page's.

import LinkRecords
import Words

/// A read of what something took, as the panel shows it.
public enum ChatUsePart: Sendable, Equatable {
    /// It is being counted.
    case reading
    /// It could not be read.
    case failed(ReadFailure)
    /// What it took.
    case shown(ChatUse)
}

/// What a chat or one answer took.
public struct ChatUse: Sendable, Equatable {
    /// The message an answer is to. Nil for a whole chat, and for an answer
    /// to no message.
    public let said: MarkedText?
    /// What it made, such as a document.
    public let created: [ChatCreated]
    /// Where it read from.
    public let sources: [ChatSource]
    /// Its cost, its time and how long it waited: "Cost", "$0.15".
    public let figures: [ChatUseFigure]
    /// The models that worked, in order of first use.
    public let models: [RunModel]
    /// How much an answer's model thought. Nil for a whole chat, and for a
    /// model with no such choice.
    public let thinking: AppWords?
    /// Where an answer's time went, the longest first.
    public let steps: [ChatUseStep]
    /// What each answer of a chat took, newest first.
    public let answers: [ChatUseAnswer]
    /// Whether those say money, or time when no paid model was used.
    public let answersCost: Bool
    /// How many older answers there are.
    public let olderAnswers: Int
}

/// A line of the part "Usage".
public struct ChatUseFigure: Sendable, Equatable {
    /// "Cost".
    public let name: AppWords
    /// "$0.15".
    public let value: AppWords
}

/// Something it made.
public struct ChatCreated: Sendable, Equatable {
    /// Which, to open beside the chat.
    public let artifact: ArtifactId
    /// Its title now.
    public let title: MarkedText
}

/// Somewhere it read from: "4 emails, Gmail: Personal" or "a.example, 3 web
/// pages".
public struct ChatSource: Sendable, Equatable {
    /// What was read in an account, before the account's name.
    public let before: AppWords?
    /// The file's path, the site or the account.
    public let name: MarkedText
    /// How many pages of a site, after its name.
    public let after: AppWords?
    /// The kind of work, for its icon.
    public let kind: StepKind
}

/// What an answer spent time on.
public struct ChatUseStep: Sendable, Equatable {
    /// "Read 3 web pages".
    public let name: StepName
    /// "13 seconds".
    public let time: AppWords
}

/// One answer in the list of a chat's.
public struct ChatUseAnswer: Sendable, Equatable {
    /// The run that gave it.
    public let run: RunId
    /// The start of the message it answers. Nil when it answers none.
    public let said: MarkedText?
    /// "$0.09", or its time.
    public let took: AppWords
}

/// What a whole chat took.
func chatUse(_ answer: UsageChatReturns, models: [Model]?) -> ChatUse {
    let paid = paidModels(answer.totals, listed: models)
    let whole = arePriced(paid, of: answer.totals, listed: models)
    return ChatUse(
        said: nil, created: answer.created.map(created), sources: answer.sources.map(source),
        figures: figures(answer.totals, models: models),
        models: usedModels(answer.totals.models, listed: models), thinking: nil, steps: [],
        answers: answer.answers.map { each in
            ChatUseAnswer(
                run: each.run, said: written(each.said),
                took: paid.isEmpty
                    ? UseWords.time(ms: each.workMs) : cost(of: each, whole: whole))
        },
        answersCost: !paid.isEmpty, olderAnswers: answer.more)
}

/// What one answer took, with how much its run was told to think.
func chatUse(_ answer: UsageAnswerReturns, thinking: Thinking?, models: [Model]?) -> ChatUse {
    ChatUse(
        said: written(answer.said), created: answer.created.map(created),
        sources: answer.sources.map(source),
        figures: figures(answer.totals, models: models),
        models: usedModels(answer.totals.models, listed: models),
        thinking: thinking.flatMap(AnswerMenuWords.thinkingLevel.known),
        steps: answer.steps.map { step in
            ChatUseStep(name: stepName(step), time: UseWords.time(ms: step.ms))
        },
        answers: [], answersCost: false, olderAnswers: 0)
}

/// What one answer of a chat cost. Where a paid model has no price, a sum
/// that leaves calls out says so, and is never shown as $0.00.
private func cost(of answer: AnswerUse, whole: Bool) -> AppWords {
    guard !whole, answer.unpricedCalls > 0 else { return moneyWords(answer.cost) }
    return answer.cost == 0 ? moneyWords(nil) : "at least " + moneyWords(answer.cost)
}

private func written(_ said: MarkedText) -> MarkedText? {
    said.text.isEmpty ? nil : said
}

/// The lines of "Usage". A chat only the model on this Mac worked in has no
/// cost to show.
private func figures(_ totals: UseTotals, models: [Model]?) -> [ChatUseFigure] {
    let paid = paidModels(totals, listed: models)
    let priced = arePriced(paid, of: totals, listed: models)
    let cost = ChatUseFigure(
        name: priced ? ChatWords.cost : ChatWords.costAtLeast, value: moneyWords(totals.cost))
    return (paid.isEmpty ? [] : [cost]) + [
        ChatUseFigure(name: ChatWords.time, value: UseWords.time(ms: totals.workMs)),
        ChatUseFigure(
            name: ChatWords.waiting,
            value: totals.waitedMs == 0 ? ChatWords.noWait : UseWords.time(ms: totals.waitedMs)),
    ]
}

/// The models that are not on this Mac. Until the settings are read none is
/// known to be, and no cost is shown.
private func paidModels(_ totals: UseTotals, listed: [Model]?) -> [String] {
    guard let listed else { return [] }
    return totals.models.filter { name in !listed.contains { $0.name == name && $0.onThisMac } }
}

/// Whether each paid model has a price in the settings. One that has none, or
/// that left the settings with calls of no known price, leaves the sum short.
private func arePriced(_ paid: [String], of totals: UseTotals, listed: [Model]?) -> Bool {
    paid.allSatisfy { name in
        listed?.first { $0.name == name }?.priced ?? (totals.unpricedCalls == 0)
    }
}

/// The models by their own names, not one the owner gave: these say what
/// answered. One that is no longer in the settings keeps the name the run
/// saved, and is not said to be on this Mac.
private func usedModels(_ used: [String], listed: [Model]?) -> [RunModel] {
    used.map { name in
        let model = listed?.first { $0.name == name }
        return RunModel(
            name: RecordText(model?.ownName ?? name), onThisMac: model?.onThisMac ?? false)
    }
}

private func created(_ made: UseCreated) -> ChatCreated {
    ChatCreated(artifact: made.artifact, title: made.title)
}

private func source(_ read: UseSource) -> ChatSource {
    let counted = StepWords.things(label: read.label, count: read.count)
    let kind = StepWords.kind(label: read.label)
    switch read.label {
    case "read_file": return ChatSource(before: nil, name: read.name, after: nil, kind: kind)
    case "read_web_page":
        // One page of a site is said by the site alone.
        return ChatSource(
            before: nil, name: read.name, after: read.count == 1 ? nil : counted, kind: kind)
    default: return ChatSource(before: counted, name: read.name, after: nil, kind: kind)
    }
}

private func stepName(_ step: UseStep) -> StepName {
    guard let label = step.label, let tool = step.tool else {
        return .words(ChatWords.modelsWork)
    }
    return StepWords.done(label: label, tool: tool, calls: step.count)
}
