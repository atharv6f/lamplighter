// Which of the words a model wrote before a step stay in the talk. Most say
// what it is about to do, so once the run is over they fold in with its steps,
// and only the answer stays in sight.

import LinkRecords

/// Of the steps with words before them, those whose words stand in the talk.
/// The words before any other step are in the row of the run's steps.
///
/// Only a run's newest words can: they say what it is doing now, or what it
/// asks about, and they are all there is to read when the run ended with
/// nothing after them. They also stay when they were the answer, and the run
/// only did something small after it.
func wordsInTheTalk(_ items: [Item], runs: [RunId: Run]) -> Set<ItemId> {
    var newest: [RunId: StepItem] = [:]
    /// The labels of each run's steps from its newest words on.
    var labels: [RunId: Set<String>] = [:]
    var answers: [RunId: String] = [:]
    for item in items {
        switch item {
        case .step(let step):
            if step.said != nil {
                newest[step.run] = step
                labels[step.run] = []
            }
            labels[step.run]?.insert(step.label)
        case .reply(let reply) where reply.replyKind != .notice:
            guard let run = reply.run else { continue }
            answers[run] = (reply.answer ?? reply.text).text
        default: continue
        }
    }
    let staying = newest.values.filter { step in
        guard let words = step.said?.text, step.state != .asking,
            runs[step.run]?.state == .ended, let answer = answers[step.run], !answer.isEmpty
        else { return true }
        let onlyKeptFacts = labels[step.run]?.isSubset(of: keepsAFact) == true
        return words.count > answer.count && (onlyKeptFacts || words.count >= longWords)
    }
    return Set(staying.map(\.id))
}

/// The steps that keep a fact, which a model does once it has answered.
private let keepsAFact: Set<String> = ["remembered_fact", "held_fact", "saved_no_fact"]

/// Words this long say more than what comes next. Those that only say that
/// were a sentence or two in the chats this was measured on, under 150
/// characters.
private let longWords = 200
