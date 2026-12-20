// The settings pages' fixtures drawn into their pages' state, as the gallery
// draws them: each page reads its fixture's answers, and the "Local" screens
// are the same pages when only the model on this Mac is chosen. A fixture
// whose answer is not the record its call gives would draw "could not be
// read" here before it did in a picture.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing
import Words

private let screensFolder = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent()  // FixtureTests
    .deletingLastPathComponent()  // Tests
    .deletingLastPathComponent()
    .appendingPathComponent("Fixtures/screens")

@MainActor private func frame(_ screen: String) throws -> ShellFrame {
    try Fixture(contentsOf: screensFolder.appendingPathComponent(screen + ".json")).pictureFrame()
}

@MainActor private func models(_ screen: String) throws -> (SetModelsState, ShellFrame) {
    let frame = try frame(screen)
    let state = setModelsState(
        SetModelsInputs(
            state: frame.state, models: frame.source.loader.state(Calls.modelList, .init()),
            facts: frame.source.store.facts, zone: frame.zone, modelTestOpens: true,
            secretAddOpens: true),
        presses: SetModelsPresses(acts: nil))
    return (state, frame)
}

@MainActor private func usage(_ screen: String) throws -> SetUsageState {
    let frame = try frame(screen)
    let loader = frame.source.loader
    return setUsageState(
        SetUsageInputs(
            state: frame.state, usage: loader.state(Calls.usageGet, .init()),
            models: loader.state(Calls.modelList, .init()), facts: frame.source.store.facts,
            zone: frame.zone),
        presses: SetUsagePresses(acts: nil))
}

@MainActor @Test func theModelsPageOffersThePaidModelOnlyWhenOneIsSetUp() throws {
    let (paid, frame) = try models("SetModels")
    #expect(frame.navigation.current == .settings(.models))
    guard case .listed(let listed) = paid.shown else {
        Issue.record("SetModels drew \(paid.shown)")
        return
    }
    #expect(listed.usesPaid)
    #expect(listed.choice == .thisMacFirst)
    #expect(listed.onThisMac.map(\.name) == [RecordText("Qwen4 35B")])
    let (local, _) = try models("SetModelsLocal")
    guard case .listed(let alone) = local.shown else {
        Issue.record("SetModelsLocal drew \(local.shown)")
        return
    }
    #expect(!alone.usesPaid)
    #expect(alone.choice == .thisMacOnly)
}

@MainActor @Test func tryAnotherModelShowsTheLastComparisonOfTheModelPicked() throws {
    let frame = try frame("ModelTest")
    let loader = frame.source.loader
    let state = modelTestState(
        ModelTestInputs(
            state: frame.state, models: loader.state(Calls.modelList, .init()),
            compared: loader.state(Calls.modelCompared, .init()),
            facts: frame.source.store.facts, operations: [:], zone: frame.zone),
        presses: ModelTestPresses(acts: nil))
    #expect(state.choices.map(\.shown) == [RecordText("Qwen4 35B"), RecordText("Example 20B")])
    #expect(state.picked == 1)
    guard case .shown(let shown) = state.comparison else {
        Issue.record("ModelTest drew \(state.comparison)")
        return
    }
    #expect(shown.rows.count == 4)
    #expect(shown.verdict == .words("No clear difference"))
}

@MainActor @Test func theRuleTriedCountsItsPastQuestions() throws {
    let frame = try frame("RuleTry")
    guard case .settings(.ruleTry(let tried?)) = frame.navigation.current else {
        Issue.record("RuleTry opened \(frame.navigation.current)")
        return
    }
    let loader = frame.source.loader
    let state = ruleTryState(
        RuleTryInputs(
            state: frame.state, tried: tried, trial: loader.state(Calls.ruleTry, tried.trialParams),
            rules: loader.state(Calls.ruleList, .init()), facts: frame.source.store.facts),
        presses: RuleTryPresses(acts: nil))
    guard case .tried(let counts) = state.trial else {
        Issue.record("RuleTry drew \(state.trial)")
        return
    }
    let counted: [Int] = [counts.wouldRemove, counts.stillAsk, counts.againstANo]
    #expect(counted == [14, 2, 0])
    #expect(state.shown == .tool(RecordText("calendar.add_private_event", look: .mono)))
}

@MainActor @Test func usageShowsMoneyOnlyWithAPaidModel() throws {
    guard case .read(let paid) = try usage("SetUsage").shown else {
        Issue.record("SetUsage was not read")
        return
    }
    #expect(paid.spend?.count == "$0.40")
    #expect(paid.week.count == 7)
    #expect(paid.week.last?.isToday == true)
    let costs: [AppWords] = paid.byModel.map(\.cost)
    #expect(costs == ["$0.40"])
    #expect(paid.byModel.map(\.model) == [RecordText("Claude Opus 5.5")])
    let local = try usage("SetUsageLocal")
    #expect(local.local)
    guard case .read(let alone) = local.shown else {
        Issue.record("SetUsageLocal was not read")
        return
    }
    #expect(alone.spend == nil)
    #expect(alone.week.isEmpty)
    #expect(alone.runs.count == "14")
}

@MainActor @Test func protectionsAndItsLimitsReadOneList() throws {
    let protections = try frame("Protections")
    let read = protections.source.loader.state(Calls.protectionList, ProtectionListParams())
    let state = protectionsState(
        ProtectionsInputs(
            state: protections.state, protections: read, facts: protections.source.store.facts,
            operations: [:], limitsOpens: true, signedSetUpOpens: false),
        presses: ProtectionsPresses(acts: nil))
    guard case .listed(let listed) = state.shown else {
        Issue.record("Protections drew \(state.shown)")
        return
    }
    #expect(listed.walls.count == 3)
    #expect(listed.nets.map(\.rate).first == .notMeasured)
    #expect(listed.signed)
    let limits = try frame("Limits").source.loader.state(
        Calls.protectionList, ProtectionListParams())
    guard case .listed(let lines) = limitsState(limits) else {
        Issue.record("Limits was not read")
        return
    }
    #expect(lines.count == 6)
}

@MainActor @Test func privacySumsTodayAndListsItOneByOne() throws {
    let privacy = try frame("SetPrivacy")
    let loader = privacy.source.loader
    let today = privacyLeftParams(.today, kind: nil, now: privacy.now(), zone: privacy.zone)
    let state = setPrivacyState(
        SetPrivacyInputs(
            today: loader.list(Calls.privacyLeft, today),
            keepHere: loader.state(Calls.privacyKeepHere, .init()), zone: privacy.zone,
            leftOpens: true, secretsOpens: true, protectionsOpens: true))
    guard case .summed = state.today else {
        Issue.record("SetPrivacy drew \(state.today)")
        return
    }
    #expect(state.keepHere == .off)
    let left = try frame("PrivacyLeft")
    let rows = privacyLeftState(
        left.source.loader.list(
            Calls.privacyLeft,
            privacyLeftParams(.today, kind: nil, now: left.now(), zone: left.zone)),
        sessions: left.source.store.sessions, zone: left.zone)
    guard case .listed(let listed, _) = rows else {
        Issue.record("PrivacyLeft drew \(rows)")
        return
    }
    let times: [AppWords] = listed.map(\.time)
    #expect(times == ["14:15", "13:25", "13:00", "10:12", "07:31"])
    #expect(listed[1].chat == RecordText("Fix the failing date test"))
}

@MainActor @Test func thePhoneIsPairedAndSendsWhatNeedsTheOwner() throws {
    let frame = try frame("SetPhone")
    let loader = frame.source.loader
    let state = setPhoneState(
        SetPhoneInputs(
            state: frame.state, phone: loader.state(Calls.phoneGet, .init()),
            settings: loader.state(Calls.settingsGet, .init()), facts: frame.source.store.facts,
            now: frame.now()),
        presses: SetPhonePresses(acts: nil))
    #expect(state.pairing == .paired)
    #expect(state.sendsNotices == true)
}

@MainActor @Test func generalShowsTheOwnersZoneAndTheTwoSwitches() throws {
    let frame = try frame("SetGeneral")
    let services = frame.services
    let presses = SetGeneralPresses(
        acts: nil, steps: services.steps, source: services.stepSource,
        switches: services.switches, alerting: services.alerting)
    let state = setGeneralState(
        SetGeneralInputs(
            state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
            facts: frame.source.store.facts, macZone: frame.macZone(),
            version: services.appVersion, setUpOpens: true, setUpRuns: false),
        switches: services.switches, presses: presses)
    #expect(state.zone.shown == .named(RecordText("Europe/London")))
    #expect(state.showInMenuBar)
    #expect(!state.notifyMe)
}

@MainActor @Test func developerShowsTheViewerAnsweringAndOpensNothingInAPicture() throws {
    let frame = try frame("SetDeveloper")
    let services = frame.services
    let state = setDeveloperState(
        state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
        facts: frame.source.store.facts, developerOpens: true, switches: services.switches,
        presses: SetDeveloperPresses(
            acts: nil, switches: services.switches, opener: services.opener))
    #expect(state.viewer == .answering(TraceAddress(port: 6006, path: "/")))
    #expect(state.port.saved == 6006)
    #expect(!state.opens)
}

@MainActor @Test func permissionsListTheRulesTheFixedRulesAndTheInstructions() throws {
    let frame = try frame("SetPermissions")
    let loader = frame.source.loader
    let state = setPermissionsState(
        SetPermissionsInputs(
            state: frame.state, settings: loader.state(Calls.settingsGet, .init()),
            rules: loader.state(Calls.ruleList, .init()),
            instructions: loader.state(Calls.instructionsGet, .init()),
            facts: frame.source.store.facts, ruleTryOpens: true),
        presses: SetPermissionsPresses(acts: nil, ids: frame.services.ids))
    guard case .listed(let listed) = state.rules else {
        Issue.record("SetPermissions drew \(state.rules)")
        return
    }
    #expect(listed.rules.count == 3)
    #expect(listed.fixed.count == 3)
    guard case .shown = state.instructions.text else {
        Issue.record("The instructions drew \(state.instructions.text)")
        return
    }
}

@MainActor @Test func secretsListTheFourSecretsAndTheFormOpensOnTheOneNamed() throws {
    let secrets = try frame("SetSecrets")
    let services = secrets.services
    let state = setSecretsState(
        SetSecretsInputs(
            state: secrets.state, secrets: secrets.source.loader.state(Calls.secretList, .init()),
            facts: secrets.source.store.facts, operations: [:], zone: secrets.zone,
            connectionsOpen: true),
        presses: SetSecretsPresses(acts: nil, steps: services.steps, source: services.stepSource))
    guard case .listed(let rows) = state.rows else {
        Issue.record("SetSecrets drew \(state.rows)")
        return
    }
    #expect(rows.map(\.secret) == SettingsSecret.allCases.map(SetSecretsName.known))
    #expect(rows.allSatisfy { $0.checked?.found == .works })
    let add = try frame("SecretAdd")
    #expect(add.navigation.current == .settings(.secretAdd(name: "anthropic")))
}
