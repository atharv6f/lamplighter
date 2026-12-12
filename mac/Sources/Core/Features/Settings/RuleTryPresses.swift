// What the owner presses on "Try a rule": "Add this rule", which puts the
// rule last in the owner's table, and its card's confirming control when
// the rule allows something and so adds standing power.

import LinkRecords
import Observation

/// The presses of "Try a rule", kept while the page is open.
@MainActor @Observable public final class RuleTryPresses {
    /// The act that adds the rule. None on a source that takes no act.
    public let add: ActControl<RulePutParams, RulePutReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        add = acts?.control(for: Calls.rulePut)
    }

    /// The owner pressed "Add this rule", with the rules' draft as the page
    /// read it.
    public func addRule(
        _ tried: SettingsRuleTried, draftHash: Hash,
        stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await add?.press(
            RulePutParams(rule: tried.rule, draftHash: draftHash), stillAsShown: stillAsShown)
    }

    /// The owner pressed the confirming control of the add's card.
    public func confirm() async {
        await add?.pressConfirming()
    }
}
