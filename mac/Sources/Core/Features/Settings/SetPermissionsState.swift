// The permissions page as one value: what each kind of work may do, what the
// owner allowed for good, a command or an opened folder, and the owner's other
// rules. What always asks is fixed in the service's code, so it is the app's own
// words and holds no state.

import LinkRecords
import Words

/// The permissions page.
public struct SetPermissionsState: Sendable, Equatable {
    /// What each kind of work may do, and the owner's other rules.
    public let rules: SetPermissionsRules
    /// The folders opened.
    public let folders: SetPermissionsFolders
    /// Which approvals macOS asks the owner to confirm. Nil until it is read.
    public let authentication: SetPermissionsAuthentication?
}

/// "Require authentication", as the service has it.
public struct SetPermissionsAuthentication: Sendable, Equatable {
    /// The choice now.
    public let chosen: Authentication
    /// It in words.
    public let shown: ShownValue
    /// Whether it may be changed now.
    public let set: MaySend
    /// The settings' mark, which a change passes back.
    public let rev: Rev
}

/// The rules, as the read has them.
public enum SetPermissionsRules: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The rules, and whether the owner can change them.
    case listed(SetPermissionsListed)
}

/// The rules once read.
public struct SetPermissionsListed: Sendable, Equatable {
    /// Each kind of work and what it may do, in the service's order.
    public let work: [SetPermissionsWork]
    /// The rules that let something through without asking.
    public let allowed: [SetPermissionsRule]
    /// The rules that ask or refuse.
    public let others: [SetPermissionsRule]
    /// Whether a kind of work may be set now.
    public let set: MaySend
    /// Whether a rule may be removed now.
    public let remove: MaySend
    /// The draft the rules were read from, which a change passes back.
    public let draftHash: Hash
}

/// One kind of work.
public struct SetPermissionsWork: Sendable, Equatable {
    /// Which it is.
    public let kind: PermissionKind
    /// Its name.
    public let name: AppWords
    /// What it may do now. Nil while the rules treat parts of it differently.
    public let decision: Decision?
    /// What it may do now, in words.
    public let shown: ShownValue
}

/// One rule as its row draws it.
public struct SetPermissionsRule: Sendable, Equatable {
    /// The id its removal names.
    public let id: String
    /// What it is for.
    public let shown: SettingsRuleShown
    /// What it decides.
    public let decision: ShownValue
}

/// The folders opened, as the read has them.
public enum SetPermissionsFolders: Sendable, Equatable {
    /// They are on their way, or this service opens none.
    case notShown
    /// They could not be read.
    case couldNotRead
    /// The folders, and whether one may be closed now.
    case listed([SetPermissionsFolder], close: MaySend)
}

/// One opened folder as its row draws it.
public struct SetPermissionsFolder: Sendable, Equatable {
    /// Its whole path, which closing it names and the pointer's help shows.
    public let path: String
    /// Its own name, the last part of the path. The whole path while another
    /// opened folder has the same name, so the owner closes the one they mean.
    public let name: RecordText
    /// What may be done in it.
    public let access: ShownValue
}

/// What the permissions page is built from.
public struct SetPermissionsInputs: Sendable {
    /// The main source's state.
    public let state: WatcherState
    /// The rules.
    public let rules: ReadState<RuleListReturns>
    /// The folders opened.
    public let folders: ReadState<DiskFolderListReturns>
    /// The owner's settings.
    public let settings: ReadState<SettingsGetReturns>
    /// What the last hello of the source said it offers.
    public let facts: LinkFacts?

    /// Gathers the inputs.
    public init(
        state: WatcherState, rules: ReadState<RuleListReturns>,
        folders: ReadState<DiskFolderListReturns>, settings: ReadState<SettingsGetReturns>,
        facts: LinkFacts?
    ) {
        self.state = state
        self.rules = rules
        self.folders = folders
        self.settings = settings
        self.facts = facts
    }
}

/// The permissions page from its inputs.
public func setPermissionsState(_ inputs: SetPermissionsInputs) -> SetPermissionsState {
    SetPermissionsState(
        rules: rules(inputs), folders: folders(inputs), authentication: authentication(inputs))
}

private func authentication(_ inputs: SetPermissionsInputs) -> SetPermissionsAuthentication? {
    guard let answer = inputs.settings.answer, let chosen = answer.settings.authentication
    else { return nil }
    return SetPermissionsAuthentication(
        chosen: chosen, shown: SetPermissionsWords.authenticationChoice.shown(chosen),
        set: inputs.state.maySend(Calls.settingsSet.row, offered: inputs.facts), rev: answer.rev)
}

private func rules(_ inputs: SetPermissionsInputs) -> SetPermissionsRules {
    switch inputs.rules {
    case .notAsked, .loading: return .loading
    case .failed: return .couldNotRead
    case .loaded(let answer):
        return .listed(
            SetPermissionsListed(
                work: answer.permissions.compactMap(work),
                allowed: answer.rules.filter { $0.decision == .allow }.map(rule),
                others: answer.rules.filter { $0.decision != .allow }.map(rule),
                set: inputs.state.maySend(Calls.permissionSet.row, offered: inputs.facts),
                remove: inputs.state.maySend(Calls.ruleRemove.row, offered: inputs.facts),
                draftHash: answer.draftHash))
    }
}

/// The row of a kind of work the app has words for.
private func work(_ permission: Permission) -> SetPermissionsWork? {
    guard case .words(let name) = SetPermissionsWords.work.shown(permission.kind) else {
        return nil
    }
    return SetPermissionsWork(
        kind: permission.kind, name: name, decision: permission.decision,
        shown: permission.decision.map(SettingsRuleWords.decision.shown)
            ?? .words(SetPermissionsWords.mixed))
}

private func rule(_ rule: Rule) -> SetPermissionsRule {
    SetPermissionsRule(
        id: rule.id, shown: SettingsRuleShown(rule),
        decision: SettingsRuleWords.decision.shown(rule.decision))
}

private func folders(_ inputs: SetPermissionsInputs) -> SetPermissionsFolders {
    switch inputs.folders {
    case .notAsked, .loading: return .notShown
    case .failed: return .couldNotRead
    case .loaded(let answer):
        let names = answer.folders.map { folderName($0.path) }
        return .listed(
            zip(answer.folders, names).map { folder, name in
                let isAlone = names.filter { $0 == name }.count == 1
                return SetPermissionsFolder(
                    path: folder.path, name: RecordText(isAlone ? name : folder.path),
                    access: SetPermissionsWords.access.shown(folder.access))
            },
            close: inputs.state.maySend(Calls.diskFolderClose.row, offered: inputs.facts))
    }
}

/// The last part of a path, or the whole of one that has no parts, such as "/".
private func folderName(_ path: String) -> String {
    path.split(separator: "/").last.map(String.init) ?? path
}
