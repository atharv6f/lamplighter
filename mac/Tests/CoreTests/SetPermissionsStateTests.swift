// The permissions page and "Try a rule": the mode said where it is chosen,
// each rule drawn by what it is for, a changed decision keeping the rule's
// place, a removal, the standing instructions, a new rule tried under a new
// id, and "Add this rule" offered only for a trial the service did not
// refuse.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "settings", "rules"]))
private let draft = Hash(rawValue: "made-up-draft")

private func line(_ text: String) -> MarkedText {
    MarkedText(text: text, source: .you, unseen: [], cut: false)
}

private let settings = ReadState<SettingsGetReturns>.loaded(
    SettingsGetReturns(
        settings: OwnerSettings(
            zone: nil, defaultMode: .auto, noticesToPhone: true, traceViewerUp: false,
            dayFollowsZone: false),
        rev: Rev(rawValue: "made-up-rev"), atPos: 3))

private let gitStatus = Rule(
    id: "made-up-git", decision: .allow, command: ["git", "status"], shipped: false)
private let noMatch = Rule(id: "made-up-empty", decision: .ask, shipped: false)
private let webTool = Rule(id: "made-up-web", decision: .ask, tool: "made_up_fetch", shipped: true)
private let cannotUndo = Rule(
    id: "made-up-undo", decision: .deny, actionClass: .irreversible, shipped: false)

private let rules = ReadState<RuleListReturns>.loaded(
    RuleListReturns(
        rules: [gitStatus, noMatch, webTool, cannotUndo],
        fixed: [FixedRule(id: "made-up-fixed", line: line("Nothing leaves this Mac."))],
        questionMinutes: 30, suggested: [webTool], draftHash: draft, atPos: 3))

private func instructions(_ text: String) -> ReadState<InstructionsGetReturns> {
    .loaded(InstructionsGetReturns(text: line(text), draftHash: draft, atPos: 3))
}

@MainActor private func page(
    settings: ReadState<SettingsGetReturns> = settings,
    instructions: ReadState<InstructionsGetReturns> = instructions("Be brief"),
    presses: SetPermissionsPresses = SetPermissionsPresses(acts: nil)
) -> SetPermissionsState {
    setPermissionsState(
        SetPermissionsInputs(
            state: .serving, settings: settings, rules: rules, instructions: instructions,
            facts: facts, ruleTryOpens: true),
        presses: presses)
}

private func listed(_ state: SetPermissionsState) -> SetPermissionsListed? {
    if case .listed(let listed) = state.rules { return listed }
    return nil
}

@MainActor @Test func theModeSaysWhatItDoesWhereItIsChosen() {
    let mode = page().mode
    #expect(mode.picked == .words("Auto"))
    #expect(mode.detail == SetPermissionsWords.modeDetail[.auto])
    #expect(mode.pick == .yes)
    let unread = page(settings: .loading).mode
    #expect(unread.picked == nil)
    #expect(unread.pick == .leftOut)
}

@MainActor @Test func eachRuleIsDrawnByWhatItIsFor() {
    let shown = listed(page())
    #expect(
        shown?.rules.map(\.shown) == [
            .command(RecordText("git status", look: .mono)),
            .tool(.named(RecordText("Made up fetch"))),
            .kind(.words("An action that cannot be undone")),
        ])
    #expect(shown?.rules.map(\.decision) == [.words("Allow"), .words("Ask"), .words("Never")])
    #expect(shown?.offered.count == 1)
    #expect(shown?.fixed == [line("Nothing leaves this Mac.")])
    #expect(shown?.addRule == true)
}

/// The params of the act the far end was sent.
private func params(_ line: [String: Json]) -> [String: Json] {
    if case .object(let params) = line["params"] { return params }
    return [:]
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChangedDecisionKeepsTheRulesPlace() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    guard let first = listed(page(presses: presses))?.rules.first else {
        Issue.record("no rule")
        return
    }
    async let changed: Void = presses.decide(.deny, for: first.ref, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("rule.put"))
    // The rule after it in the table is the one that names nothing, which
    // the page leaves out but the table keeps.
    #expect(params(sent)["before"] == .string("made-up-empty"))
    #expect(params(sent)["draft_hash"] == .string("made-up-draft"))
    guard case .object(let rule) = params(sent)["rule"] else {
        Issue.record("no rule sent")
        return
    }
    #expect(rule["id"] == .string("made-up-git"))
    #expect(rule["decision"] == .string("deny"))
    #expect(rule["command"] == .array([.string("git"), .string("status")]))
    await farEnd.write(resultLine(callNumber(sent), RulePutReturns(atPos: 4)))
    await changed
    #expect(presses.ruleAct == .done)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRemovalNamesTheRuleAndTheDraft() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    guard let last = listed(page(presses: presses))?.rules.last else {
        Issue.record("no rule")
        return
    }
    async let removed: Void = presses.removeRule(last.ref, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("rule.remove"))
    #expect(params(sent)["id"] == .string("made-up-undo"))
    #expect(params(sent)["draft_hash"] == .string("made-up-draft"))
    await farEnd.write(
        refusalLine(callNumber(sent), madeUpRefusal("changed_since_shown", kind: .conflict)))
    await removed
    #expect(presses.ruleAct != .done)
    #expect(presses.ruleAct == presses.remove?.state)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theInstructionsAreShownAndSavedAsTyped() async {
    #expect(page(instructions: instructions("")).instructions.text == .none)
    let shown = page().instructions
    #expect(shown.text == .shown(line("Be brief")))
    #expect(shown.edit == .yes)
    #expect(page(instructions: .loading).instructions.edit == .leftOut)
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = SetPermissionsPresses(acts: rig.runner)
    async let saved: Void = presses.saveInstructions(
        "Be brief. Say which file.", draftHash: draft, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("instructions.save"))
    #expect(params(sent)["text"] == .string("Be brief. Say which file."))
    #expect(params(sent)["draft_hash"] == .string("made-up-draft"))
    await farEnd.write(resultLine(callNumber(sent), InstructionsSaveReturns(atPos: 4)))
    await saved
}

@MainActor @Test func aNewRuleIsTriedUnderANewIdOnlyWhenItNamesSomething() {
    let presses = SetPermissionsPresses(acts: nil)
    var form = SettingsRuleForm()
    form.typed = "  "
    #expect(!form.canTry)
    #expect(presses.tryRule(form, taken: []) == nil)
    form.typed = " git  log "
    form.decision = .allow
    // A command's words go with the tool that runs commands: the service
    // refuses them alone.
    #expect(
        presses.tryRule(form, taken: [])?.rule
            == Rule(
                id: "allow_git_log", decision: .allow, tool: "shell", command: ["git", "log"],
                shipped: false))
    form.kind = .tool
    #expect(presses.tryRule(form, taken: []) == nil)
    form.typed = "made_up__fetch"
    #expect(presses.tryRule(form, taken: [])?.rule.tool == "made_up__fetch")
    form.kind = .kind
    form.actionClass = .externalMessage
    #expect(presses.tryRule(form, taken: [])?.rule.actionClass == .externalMessage)
    let offered = listed(page())?.offered.first.flatMap { presses.tryOffered($0.ref) }
    #expect(offered?.rule.id == "made-up-web")
    // The rule the page leaves out still holds its id.
    #expect(listed(page())?.ids.contains("made-up-empty") == true)
}

@MainActor @Test func aNewRulesIdIsItsOwnWordsInTheFormTheServiceTakes() {
    // The service's form for a rule id: a letter first, then a-z, 0-9 and
    // _, 64 at most. A question the rule raises names it by this id.
    let serviceForm = /[a-z][a-z0-9_]{0,63}/
    let presses = SetPermissionsPresses(acts: nil)
    var form = SettingsRuleForm()
    form.typed = "./made-up.sh --Fast"
    #expect(presses.tryRule(form, taken: [])?.rule.id == "ask_made_up_sh_fast")
    form.typed = String(repeating: "word ", count: 30)
    let long = presses.tryRule(form, taken: [])?.rule.id ?? ""
    #expect(long.wholeMatch(of: serviceForm) != nil, "\(long)")
    // An id the table holds already is not given again.
    form.typed = "date"
    #expect(presses.tryRule(form, taken: ["ask_date"])?.rule.id == "ask_date_2")
    #expect(presses.tryRule(form, taken: ["ask_date", "ask_date_2"])?.rule.id == "ask_date_3")
    form.kind = .kind
    form.actionClass = .externalMessage
    let kind = presses.tryRule(form, taken: [])?.rule.id ?? ""
    #expect(kind.wholeMatch(of: serviceForm) != nil, "\(kind)")
}

@MainActor @Test func aToolIsPickedFromTheOnesItsWordsFind() {
    var form = SettingsRuleForm()
    form.kind = .tool
    form.typed = "fetch"
    #expect(form.toolsFound.map(\.tool) == ["web_fetch"])
    // Words alone name no tool: a rule for "fetch" would never match.
    #expect(!form.canTry)
    form.pick(tool: "web_fetch")
    #expect(form.typed == "Fetch a web page")
    #expect(form.toolsFound.isEmpty)
    #expect(SetPermissionsPresses(acts: nil).tryRule(form, taken: [])?.rule.tool == "web_fetch")
    // Typing over the picked tool's words lets the pick go.
    form.typed = "Fetch a web"
    #expect(!form.canTry)
    #expect(form.toolsFound.map(\.tool) == ["web_fetch"])
}

@MainActor @Test func theToolsFoundAreFewEnoughToReadAtAGlance() {
    var form = SettingsRuleForm()
    form.kind = .tool
    form.typed = "a"
    #expect(form.toolsFound.count == 6)
    form.typed = "  "
    #expect(form.toolsFound.isEmpty)
}

private let tried = SettingsRuleTried(
    id: "made-up-new", decision: .allow, match: .command(["git", "log"], tool: "shell"))

private func trial(refused: MarkedText? = nil) -> ReadState<RuleTryReturns> {
    .loaded(
        RuleTryReturns(
            trial: RuleTrial(
                lookedAt: 1_200, wouldRemove: 14, stillAsk: 2, againstANo: 0, examples: [],
                refused: refused),
            atPos: 3))
}

@MainActor private func tryPage(
    _ read: ReadState<RuleTryReturns>, presses: RuleTryPresses = RuleTryPresses(acts: nil)
) -> RuleTryState {
    ruleTryState(
        RuleTryInputs(state: .serving, tried: tried, trial: read, rules: rules, facts: facts),
        presses: presses)
}

@MainActor @Test func aRuleIsOfferedOnlyForATrialTheServiceDidNotRefuse() {
    let shown = tryPage(trial())
    #expect(shown.shown == .command(RecordText("git log", look: .mono)))
    #expect(shown.decision == .words("Allow"))
    #expect(
        shown.trial
            == .tried(
                RuleTryCounts(
                    lookedAt: "1,200", wouldRemove: 14, stillAsk: 2, againstANo: 0, refused: nil)))
    #expect(shown.add == .yes)
    #expect(tryPage(.loading).add == .leftOut)
    #expect(tryPage(.failed(.noAnswer)).trial == .couldNotRead)
    #expect(tryPage(trial(refused: line("It follows outside text."))).add == .leftOut)
}

@MainActor @Test(.timeLimit(.minutes(1))) func addingTheRulePutsTheOneTried() async {
    let rig = ActRig(capabilities: ["link", "rules"])
    let farEnd = await rig.link.connect()
    let presses = RuleTryPresses(acts: rig.runner)
    async let added: Void = presses.addRule(tried, draftHash: draft, stillAsShown: { true })
    let sent = await sentCall(farEnd)
    #expect(sent["method"] == .string("rule.put"))
    #expect(params(sent)["before"] == nil)
    guard case .object(let rule) = params(sent)["rule"] else {
        Issue.record("no rule sent")
        return
    }
    #expect(rule["id"] == .string("made-up-new"))
    #expect(rule["decision"] == .string("allow"))
    await farEnd.write(resultLine(callNumber(sent), RulePutReturns(atPos: 4)))
    await added
    #expect(tryPage(trial(), presses: presses).act == .done)
}

@MainActor @Test func aRuleIsStillAsDrawnOnlyWhileTheDraftIsTheSame() {
    guard let first = listed(page())?.rules.first, case .loaded(let now) = rules else {
        Issue.record("no rule")
        return
    }
    #expect(first.ref.isDrawn(from: now))
    let changed = RuleListReturns(
        rules: now.rules, fixed: now.fixed, questionMinutes: 30, suggested: [],
        draftHash: Hash(rawValue: "made-up-other-draft"), atPos: 4)
    #expect(!first.ref.isDrawn(from: changed))
}

@Test func theModesNoteSaysPlainlyThatNoModeSkipsEveryQuestion() {
    // The hand test read "and no mode never asks", a double negative.
    #expect(!SetPermissionsWords.modeNote.text.contains("no mode never"))
    #expect(SetPermissionsWords.modeNote.text.hasSuffix("there is no mode that never asks."))
}

@MainActor @Test func theStrongerConfirmationsNoteSaysWhetherThePhoneCanGiveIt() {
    func note(_ proofs: [ProofKind]) -> String {
        let facts = LinkFacts(
            hello: MadeUp.hello(["link", "watch", "settings", "rules"], proofs: proofs))
        return setPermissionsState(
            SetPermissionsInputs(
                state: .serving, settings: settings, rules: rules,
                instructions: instructions("Be brief"), facts: facts, ruleTryOpens: true),
            presses: SetPermissionsPresses(acts: nil)
        ).strongerNote.text
    }
    #expect(
        note([.presence, .code])
            == "It holds in every mode. On the phone it is a four-digit code typed for that one question."
    )
    #expect(
        note([.signature])
            == "It holds in every mode. It cannot be given on the phone, only on this Mac.")
    #expect(note([]) == "It holds in every mode.")
}
