// What the owner presses on the permissions page: the mode a new chat
// starts in, a rule's decision, a rule's removal, the standing
// instructions' save, and "Try it" on a new rule. Each change goes to the
// service, which asks for the stronger confirmation when it adds power.

import LinkRecords
import Observation
import Ports

/// The permissions page's presses, kept while the page is open.
@MainActor @Observable public final class SetPermissionsPresses {
    /// The act that sets the mode. None on a source that takes no act.
    public let mode: ActControl<SettingsSetParams, SettingsSetReturns>?
    /// The act that changes a rule's decision.
    public let put: ActControl<RulePutParams, RulePutReturns>?
    /// The act that removes a rule.
    public let remove: ActControl<RuleRemoveParams, RuleRemoveReturns>?
    /// The act that saves the standing instructions.
    public let instructions: ActControl<InstructionsSaveParams, InstructionsSaveReturns>?
    /// Whether the rule act pressed last was a removal: the page shows
    /// that act's state and card.
    private var removedLast = false

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        mode = acts?.control(for: Calls.settingsSet)
        put = acts?.control(for: Calls.rulePut)
        remove = acts?.control(for: Calls.ruleRemove)
        instructions = acts?.control(for: Calls.instructionsSave)
    }

    /// The owner picked the mode a new chat starts in, with the settings'
    /// mark as the page drew it.
    public func pickMode(
        _ picked: PermissionMode, shownRev: Rev, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await mode?.press(
            SettingsSetParams(defaultMode: picked, rev: shownRev), stillAsShown: stillAsShown)
    }

    /// The owner picked what a rule decides. The rule keeps its place.
    public func decide(
        _ decision: Decision, for ref: SetPermissionsRuleRef,
        stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        let old = ref.rule
        let rule = Rule(
            id: old.id, decision: decision, tool: old.tool, actionClass: old.actionClass,
            command: old.command, shipped: old.shipped)
        removedLast = false
        await put?.press(
            RulePutParams(rule: rule, before: ref.before, draftHash: ref.draftHash),
            stillAsShown: stillAsShown)
    }

    /// The owner removed a rule.
    public func removeRule(
        _ ref: SetPermissionsRuleRef, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        removedLast = true
        await remove?.press(
            RuleRemoveParams(id: ref.rule.id, draftHash: ref.draftHash),
            stillAsShown: stillAsShown)
    }

    /// The owner pressed the confirming control of the last rule act's card.
    public func confirmRule() async {
        if removedLast {
            await remove?.pressConfirming()
        } else {
            await put?.pressConfirming()
        }
    }

    /// Where the rule act pressed last is.
    public var ruleAct: ActState {
        (removedLast ? remove?.state : put?.state) ?? .ready
    }

    /// The card of the rule act pressed last, while it shows one.
    public var ruleCard: ChallengeCard? {
        removedLast ? remove?.card : put?.card
    }

    /// The owner saved the standing instructions as typed.
    public func saveInstructions(
        _ typed: String, draftHash: Hash, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await instructions?.press(
            InstructionsSaveParams(text: typed, draftHash: draftHash), stillAsShown: stillAsShown)
    }

    /// The owner pressed "Try it" on a new rule: the rule "Try a rule" opens
    /// with, under an id made from its words that no rule of the table
    /// holds. Nil while the form names nothing.
    public func tryRule(_ form: SettingsRuleForm, taken: Set<String>) -> SettingsRuleTried? {
        guard let match = form.match else { return nil }
        return SettingsRuleTried(
            id: SettingsRuleTried.ruleId(for: match, deciding: form.decision, taken: taken),
            decision: form.decision, match: match)
    }

    /// The owner pressed a rule the service offers: "Try a rule" opens with
    /// it as offered.
    public func tryOffered(_ ref: SetPermissionsRuleRef) -> SettingsRuleTried? {
        SettingsRuleTried(offered: ref.rule)
    }
}
