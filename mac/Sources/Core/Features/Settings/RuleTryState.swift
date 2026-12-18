// "Try a rule" as one value: the rule, what it would have done to the
// owner's past questions, and "Add this rule", which is offered only once
// the trial is read and the service did not say the rule can never be
// added.

import LinkRecords
import Words

/// The page that tries a rule.
public struct RuleTryState: Sendable, Equatable {
    /// What the rule is for.
    public let shown: SettingsRuleShown
    /// What it decides.
    public let decision: ShownValue
    /// What it would have done.
    public let trial: RuleTryTrial
    /// Whether "Add this rule" may be pressed now.
    public let add: MaySend
    /// Where the add is.
    public let act: ActState
}

/// The trial, as the read has it.
public enum RuleTryTrial: Sendable, Equatable {
    /// It is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// What the rule would have done.
    case tried(RuleTryCounts)
}

/// What the rule would have done to the past questions.
public struct RuleTryCounts: Sendable, Equatable {
    /// "Tried against your last" this many questions.
    public let lookedAt: AppWords
    /// Questions it would have removed, all answered yes.
    public let wouldRemove: Int
    /// Questions a fixed rule or the stronger confirmation would still ask.
    public let stillAsk: Int
    /// Questions answered no that it would have allowed.
    public let againstANo: Int
    /// Why it can never be added, in the service's words, when it cannot.
    public let refused: MarkedText?
}

/// What "Try a rule" is built from beyond its presses.
public struct RuleTryInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The rule tried.
    public let tried: SettingsRuleTried
    /// The trial.
    public let trial: ReadState<RuleTryReturns>
    /// The rules, for the draft an add passes back.
    public let rules: ReadState<RuleListReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?

    /// Gathers the inputs.
    public init(
        state: WatcherState, tried: SettingsRuleTried, trial: ReadState<RuleTryReturns>,
        rules: ReadState<RuleListReturns>, facts: LinkFacts?
    ) {
        self.state = state
        self.tried = tried
        self.trial = trial
        self.rules = rules
        self.facts = facts
    }
}

extension SettingsRuleTried {
    /// What "Try a rule" reads: the rule against the service's own number
    /// of past questions.
    public var trialParams: RuleTryParams { RuleTryParams(rule: rule) }
}

/// "Try a rule" from its inputs and its act.
@MainActor public func ruleTryState(_ inputs: RuleTryInputs, presses: RuleTryPresses)
    -> RuleTryState
{
    let trial: RuleTryTrial
    var addable = false
    switch inputs.trial {
    case .notAsked, .loading: trial = .loading
    case .failed: trial = .couldNotRead
    case .loaded(let answer):
        let found = answer.trial
        trial = .tried(
            RuleTryCounts(
                lookedAt: countWords(found.lookedAt), wouldRemove: found.wouldRemove,
                stillAsk: found.stillAsk, againstANo: found.againstANo, refused: found.refused))
        addable = found.refused == nil
    }
    let rulesRead = if case .loaded = inputs.rules { true } else { false }
    return RuleTryState(
        shown: inputs.tried.match.shown,
        decision: SettingsRuleWords.decision.shown(inputs.tried.decision),
        trial: trial,
        add: addable && rulesRead
            ? inputs.state.maySend(Calls.rulePut.row, offered: inputs.facts) : .leftOut,
        act: presses.add?.state ?? .ready)
}
