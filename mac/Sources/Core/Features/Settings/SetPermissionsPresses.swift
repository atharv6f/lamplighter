// What the owner presses on the permissions page: what a kind of work may do, a
// rule's removal, and an opened folder's closing. Each goes to the service,
// which asks for the stronger confirmation when it adds power.

import LinkRecords
import Observation
import Ports

/// The permissions page's presses, kept while the page is open.
@MainActor @Observable public final class SetPermissionsPresses {
    /// The act that sets a kind of work. None on a source that takes no act.
    public let setting: ActControl<PermissionSetParams, PermissionSetReturns>?
    /// The act that removes a rule.
    public let removing: ActControl<RuleRemoveParams, RuleRemoveReturns>?
    /// The act that closes a folder.
    public let closing: ActControl<DiskFolderCloseParams, DiskFolderCloseReturns>?

    /// The presses of a page drawn from a source with this act runner.
    public init(acts: ActRunner?) {
        setting = acts?.control(for: Calls.permissionSet)
        removing = acts?.control(for: Calls.ruleRemove)
        closing = acts?.control(for: Calls.diskFolderClose)
    }

    /// Whether an act on the rules is on its way or asks the owner. A second one
    /// would be a change to a draft that is about to be another.
    public var isChangingRules: Bool {
        setting?.state.isAtAnEnd == false || removing?.state.isAtAnEnd == false
    }

    /// The owner picked what a kind of work may do. `draftHash` is the draft the
    /// page drew, and `stillAsShown` whether the rules still have it.
    public func decide(
        _ decision: Decision, for kind: PermissionKind, draftHash: Hash,
        stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await setting?.press(
            PermissionSetParams(kind: kind, decision: decision, draftHash: draftHash),
            stillAsShown: stillAsShown)
    }

    /// The owner removed a rule.
    public func removeRule(
        _ id: String, draftHash: Hash, stillAsShown: @escaping @MainActor () -> Bool
    ) async {
        await removing?.press(
            RuleRemoveParams(id: id, draftHash: draftHash), stillAsShown: stillAsShown)
    }

    /// The owner closed an opened folder.
    public func closeFolder(_ path: String) async {
        await closing?.press(DiskFolderCloseParams(path: path))
    }

    /// The page went away: what waited for the owner is given up.
    public func leave() {
        setting?.leave()
        removing?.leave()
        closing?.leave()
    }
}
