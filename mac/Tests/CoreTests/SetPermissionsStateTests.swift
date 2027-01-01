// The permissions page: what each kind of work may do, what the owner allowed
// for good with its removal, their other rules, and the folders opened with
// their closing.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(
    hello: MadeUp.hello(["link", "watch", "settings", "rules", "disk_folders"]))
private let draft = Hash(rawValue: "made-up-draft")

private let gitStatus = Rule(
    id: "made-up-git", decision: .allow, tool: "shell", command: ["git", "status"])
private let noMatch = Rule(id: "made-up-empty", decision: .allow)
private let webTool = Rule(id: "made-up-web", decision: .ask, tool: "made_up_fetch")
private let cannotUndo = Rule(
    id: "made-up-undo", decision: .deny, actionClass: .irreversible)

private let rules = ReadState<RuleListReturns>.loaded(
    RuleListReturns(
        permissions: [
            Permission(kind: .readFiles, decision: .allow), Permission(kind: .runCommands),
            Permission(kind: PermissionKind(rawValue: "made_up"), decision: .ask),
        ],
        rules: [gitStatus, noMatch, webTool, cannotUndo], draftHash: draft, atPos: 3))

private func folders(_ paths: [String]) -> ReadState<DiskFolderListReturns> {
    .loaded(
        DiskFolderListReturns(
            folders: paths.map {
                DiskFolder(
                    path: $0, access: .read,
                    openedAt: Time(Date(timeIntervalSince1970: 1_796_854_504)))
            },
            rev: Rev(rawValue: "made-up-rev"), atPos: 3))
}

private func ownerSettings(_ authentication: Authentication?) -> OwnerSettings {
    OwnerSettings(
        zone: "Europe/Lisbon", defaultMode: .auto, defaultThinking: .normal,
        defaultAnswers: .normal, noticesToPhone: true, traceViewerUp: false,
        dayFollowsZone: false, authentication: authentication)
}

private func settings(_ authentication: Authentication?) -> ReadState<SettingsGetReturns> {
    .loaded(
        SettingsGetReturns(
            settings: ownerSettings(authentication), rev: Rev(rawValue: "made-up-settings"),
            atPos: 3))
}

private func page(
    _ read: ReadState<RuleListReturns> = rules,
    folders opened: ReadState<DiskFolderListReturns> = folders(["/made-up/House papers"]),
    settings: ReadState<SettingsGetReturns> = settings(.sensitive),
    state: WatcherState = .serving
) -> SetPermissionsState {
    setPermissionsState(
        SetPermissionsInputs(
            state: state, rules: read, folders: opened, settings: settings, facts: facts))
}

private func listed(_ state: SetPermissionsState) -> SetPermissionsListed? {
    if case .listed(let listed) = state.rules { return listed }
    return nil
}

private func folderNames(_ paths: [String]) -> [RecordText]? {
    if case .listed(let rows, _) = page(folders: folders(paths)).folders { return rows.map(\.name) }
    return nil
}

@Test func eachKindOfWorkSaysWhatItMayDo() {
    let shown = listed(page())?.work
    // A kind this app has no words for is left out: nothing says what it is.
    #expect(shown?.map(\.kind) == [.readFiles, .runCommands])
    #expect(shown?.map(\.shown) == [.words("Allow"), .words("Mixed")])
    #expect(shown?.map(\.decision) == [.allow, nil])
    #expect(listed(page())?.set == .yes)
    #expect(listed(page(state: .reconnecting))?.set == .disabled(.reconnecting))
    #expect(page(.loading).rules == .loading)
    #expect(page(.failed(.noAnswer)).rules == .couldNotRead)
}

@Test func whatIsAllowedStandsApartFromTheOwnersOtherRules() {
    let shown = listed(page())
    #expect(
        shown?.allowed.map(\.shown) == [
            .command(RecordText("git status", look: .mono)),
            // What lets something through is listed even when the app can't
            // say what it is for, since here is where it is taken back.
            .kind(.notKnown(RecordText("made-up-empty", look: .mono))),
        ])
    #expect(
        shown?.others.map(\.shown) == [
            .tool(.named(RecordText("Made up fetch"))),
            .kind(.words("Anything that can't be undone")),
        ])
    #expect(shown?.others.map(\.decision) == [.words("Ask"), .words("Never")])
    #expect(shown?.draftHash == draft)
}

@Test func anOpenedFolderIsNamedByItsLastPartUnlessTwoHaveTheSame() {
    #expect(
        folderNames(["/made-up/House papers", "/"]) == ["House papers", "/"].map { RecordText($0) })
    #expect(
        folderNames(["/made-up/a/Notes", "/made-up/b/Notes", "/made-up/Bills"])
            == ["/made-up/a/Notes", "/made-up/b/Notes", "Bills"].map { RecordText($0) })
    #expect(page(folders: .loading).folders == .notShown)
    #expect(page(folders: .failed(.noAnswer)).folders == .couldNotRead)
}

/// The params of the act the far end was sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    if case .object(let params) = line["params"] { return params }
    return [:]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aKindOfWorkIsSetWithTheDraftThePageDrew() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    async let set: Void = presses.decide(
        .ask, for: .runCommands, draftHash: draft, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("permission.set"))
    #expect(params(sent)["kind"] == .string("run_commands"))
    #expect(params(sent)["decision"] == .string("ask"))
    #expect(params(sent)["draft_hash"] == .string("made-up-draft"))
    #expect(presses.isChangingRules)
    await farEnd.write(resultLine(callNumber(sent), PermissionSetReturns(atPos: 4)))
    await set
    #expect(presses.setting?.state == .done)
    #expect(!presses.isChangingRules)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRemovalNamesTheRuleAndTheDraft() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    async let removed: Void = presses.removeRule(
        "made-up-git", draftHash: draft, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("rule.remove"))
    #expect(params(sent)["id"] == .string("made-up-git"))
    #expect(params(sent)["draft_hash"] == .string("made-up-draft"))
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await removed
    #expect(presses.removing?.state != .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func closingAFolderNamesItsWholePath() async {
    let rig = ActRig(capabilities: ["link", "disk_folders"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    async let closed: Void = presses.closeFolder("/made-up/House papers")
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("disk_folder.close"))
    #expect(params(sent)["path"] == .string("/made-up/House papers"))
    // Closing a folder is no change to the rules.
    #expect(!presses.isChangingRules)
    await farEnd.write(resultLine(callNumber(sent), DiskFolderCloseReturns(atPos: 4)))
    await closed
    #expect(presses.closing?.state == .done)
}

@Test func whichApprovalsNeedAuthenticationIsShownAsTheServiceHasIt() {
    let shown = page().authentication
    #expect(shown?.chosen == .sensitive && shown?.shown == .words("Sensitive actions"))
    #expect(shown?.set == .yes)
    #expect(page(settings: settings(.all)).authentication?.shown == .words("All approvals"))
    #expect(page(settings: settings(.never)).authentication?.shown == .words("Never"))
    #expect(page(state: .reconnecting).authentication?.set == .disabled(.reconnecting))
    // Not read yet, or a service that knows no such setting: no row.
    #expect(page(settings: .loading).authentication == nil)
    #expect(page(settings: settings(nil)).authentication == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theAuthenticationPickedIsSentAlone() async {
    let rig = ActRig(capabilities: ["link", "settings"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    async let set: Void = presses.require(
        .all, shownRev: Rev(rawValue: "made-up-settings"), stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("settings.set"))
    #expect(params(sent)["authentication"] == .string("all"))
    #expect(params(sent)["rev"] == .string("made-up-settings"))
    #expect(params(sent)["zone"] == nil && params(sent)["default_mode"] == nil)
    await farEnd.write(
        resultLine(
            callNumber(sent), SettingsSetReturns(settings: ownerSettings(.all), atPos: 4)))
    await set
    #expect(presses.authentication?.state == .done)
}
