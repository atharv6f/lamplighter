// The permissions page as one value: the mode a new chat starts in, the
// owner's rules with what each decides, the rules the service offers, the
// three fixed rules, and the standing instructions. The stronger
// confirmation's two groups are the app's own words and hold no state.

import LinkRecords
import Words

/// The permissions page.
public struct SetPermissionsState: Sendable, Equatable {
    /// The mode a new chat starts in.
    public let mode: SetPermissionsMode
    /// The owner's rules, the offered ones and the fixed ones.
    public let rules: SetPermissionsRules
    /// The standing instructions.
    public let instructions: SetPermissionsInstructions
    /// The note under the stronger confirmation's group, with whether the
    /// phone can give it once the service has said.
    public let strongerNote: AppWords
}

/// "A new chat starts in" and its menu.
public struct SetPermissionsMode: Sendable, Equatable {
    /// The mode picked, while the settings are read.
    public let picked: ShownValue?
    /// What the mode does, under the row.
    public let detail: AppWords?
    /// Whether the menu may change it now.
    public let pick: MaySend
    /// Where the last change's act is.
    public let act: ActState
}

/// The rules, as the read has them.
public enum SetPermissionsRules: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The rules, and what the owner can change.
    case listed(SetPermissionsListed)
}

/// The rules once read.
public struct SetPermissionsListed: Sendable, Equatable {
    /// The owner's rules, in the order they are matched.
    public let rules: [SetPermissionsRule]
    /// Rules the service offers for a yes the owner keeps giving.
    public let offered: [SetPermissionsRule]
    /// The three fixed rules, in their own words.
    public let fixed: [MarkedText]
    /// Whether a rule may be changed or removed now.
    public let change: MaySend
    /// Where the last change or removal is.
    public let act: ActState
    /// Whether "Add a rule" is drawn: "Try a rule" opens and its read may
    /// be sent.
    public let addRule: Bool
    /// The id of every rule in the table, those the page leaves out
    /// included, so a new rule is given one of its own.
    public let ids: Set<String>
}

/// One rule as its row draws it.
public struct SetPermissionsRule: Sendable, Equatable {
    /// What it is for.
    public let shown: SettingsRuleShown
    /// What it decides.
    public let decision: ShownValue
    /// The rule and where it stands, for the presses.
    public let ref: SetPermissionsRuleRef
}

/// A rule and the rule after it, as the page read them: a change puts the
/// rule back before the same one, so the order the rules are matched in
/// stays as it was.
public struct SetPermissionsRuleRef: Sendable, Equatable {
    let rule: Rule
    let before: String?
    let draftHash: Hash

    /// Whether the rules read now are still the draft this rule was drawn
    /// from, so a change sent with it is a change to what the owner saw.
    public func isDrawn(from rules: RuleListReturns) -> Bool {
        rules.draftHash == draftHash
    }
}

/// The standing instructions, as the read has them.
public struct SetPermissionsInstructions: Sendable, Equatable {
    /// The words, or why they are not shown.
    public let text: SetPermissionsText
    /// The draft they were read from, which a save passes back.
    public let draftHash: Hash?
    /// Whether "Edit" may save now.
    public let edit: MaySend
    /// Where the last save is.
    public let act: ActState
}

/// The instructions' words.
public enum SetPermissionsText: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The owner has written none.
    case none
    /// The words, whole.
    case shown(MarkedText)
}

/// What the permissions page is built from beyond its presses.
public struct SetPermissionsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The settings, as the base read holds them.
    public let settings: ReadState<SettingsGetReturns>
    /// The rules.
    public let rules: ReadState<RuleListReturns>
    /// The standing instructions.
    public let instructions: ReadState<InstructionsGetReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?
    /// Whether the gate opens "Try a rule".
    public let ruleTryOpens: Bool

    /// Gathers the inputs.
    public init(
        state: WatcherState, settings: ReadState<SettingsGetReturns>,
        rules: ReadState<RuleListReturns>, instructions: ReadState<InstructionsGetReturns>,
        facts: LinkFacts?, ruleTryOpens: Bool
    ) {
        self.state = state
        self.settings = settings
        self.rules = rules
        self.instructions = instructions
        self.facts = facts
        self.ruleTryOpens = ruleTryOpens
    }
}

/// The permissions page from its inputs and its acts.
@MainActor public func setPermissionsState(
    _ inputs: SetPermissionsInputs, presses: SetPermissionsPresses
) -> SetPermissionsState {
    SetPermissionsState(
        mode: mode(inputs, presses),
        rules: rules(inputs, presses),
        instructions: instructions(inputs, presses),
        strongerNote: strongerNote(inputs.facts))
}

/// The stronger confirmation's note: the phone's code stopped counting when
/// a signing key was anchored.
private func strongerNote(_ facts: LinkFacts?) -> AppWords {
    switch phoneGivesStrongerYes(facts) {
    case nil: SetPermissionsWords.strongerNote
    case true?: SetPermissionsWords.strongerNote + " " + SetPermissionsWords.strongerByCode
    case false?:
        SetPermissionsWords.strongerNote + " " + SetPermissionsWords.strongerOnThisMacOnly
    }
}

@MainActor private func mode(_ inputs: SetPermissionsInputs, _ presses: SetPermissionsPresses)
    -> SetPermissionsMode
{
    guard case .loaded(let answer) = inputs.settings else {
        return SetPermissionsMode(picked: nil, detail: nil, pick: .leftOut, act: .ready)
    }
    let mode = answer.settings.defaultMode
    return SetPermissionsMode(
        picked: SharedWords.permissionMode.shown(mode),
        detail: SetPermissionsWords.modeDetail[mode],
        pick: inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts),
        act: presses.mode?.state ?? .ready)
}

@MainActor private func rules(_ inputs: SetPermissionsInputs, _ presses: SetPermissionsPresses)
    -> SetPermissionsRules
{
    switch inputs.rules {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        let tryOffered = inputs.state.maySend(Calls.ruleTry.row, offered: inputs.facts)
        return .listed(
            SetPermissionsListed(
                rules: rows(answer.rules, draftHash: answer.draftHash),
                offered: rows(answer.suggested, draftHash: answer.draftHash),
                fixed: answer.fixed.map(\.line),
                change: inputs.state.maySend(Calls.rulePut.row, offered: inputs.facts),
                act: presses.ruleAct,
                addRule: inputs.ruleTryOpens && tryOffered != .leftOut,
                ids: Set(answer.rules.map(\.id))))
    }
}

/// The rows of rules the app can draw, each with the rule after it. A rule
/// that names none of the three things a rule is for is left out.
private func rows(_ rules: [Rule], draftHash: Hash) -> [SetPermissionsRule] {
    rules.indices.compactMap { index in
        let rule = rules[index]
        guard let match = SettingsRuleMatch(rule) else { return nil }
        let next = rules.index(after: index)
        return SetPermissionsRule(
            shown: match.shown,
            decision: SettingsRuleWords.decision.shown(rule.decision),
            ref: SetPermissionsRuleRef(
                rule: rule, before: next < rules.endIndex ? rules[next].id : nil,
                draftHash: draftHash))
    }
}

@MainActor private func instructions(
    _ inputs: SetPermissionsInputs, _ presses: SetPermissionsPresses
) -> SetPermissionsInstructions {
    let act = presses.instructions?.state ?? .ready
    switch inputs.instructions {
    case .notAsked, .loading:
        return SetPermissionsInstructions(
            text: .loading, draftHash: nil, edit: .leftOut, act: act)
    case .failed:
        return SetPermissionsInstructions(
            text: .couldNotRead, draftHash: nil, edit: .leftOut, act: act)
    case .loaded(let answer):
        return SetPermissionsInstructions(
            text: answer.text.text.isEmpty ? .none : .shown(answer.text),
            draftHash: answer.draftHash,
            edit: inputs.state.maySend(Calls.instructionsSave.row, offered: inputs.facts),
            act: act)
    }
}
