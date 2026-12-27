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

@MainActor private func models(_ screen: String) throws -> (SetModelsListed, ShellFrame) {
    let frame = try frame(screen)
    let state = setModelsState(
        SetModelsInputs(
            state: frame.state, facts: frame.source.store.facts, loader: frame.source.loader),
        presses: SetModelsPresses(acts: nil, steps: nil, source: .main))
    guard case .listed(let listed) = state else {
        Issue.record("\(screen) drew \(state)")
        throw CocoaError(.fileReadCorruptFile)
    }
    return (listed, frame)
}

/// The usage page a screen draws, with its models' list left at five rows.
@MainActor private func usage(_ screen: String) throws -> SetUsageRead {
    let frame = try frame(screen)
    let loader = frame.source.loader
    let choice = SettingsWindow.of(frame.navigation, local: frame.local).usage
    let state = setUsageState(
        SetUsageInputs(
            choice: choice, bars: loader.state(Calls.usageView, choice.barsRead),
            list: loader.state(Calls.usageView, choice.listRead),
            models: loader.state(Calls.modelList, .init())))
    guard case .read(let read) = state else {
        Issue.record("\(screen) drew \(state)")
        throw CocoaError(.fileReadCorruptFile)
    }
    return read
}

@MainActor @Test func theModelsPageHasItsAccountsAndTheModelsOnThisMac() throws {
    let (listed, frame) = try models("SetModels")
    #expect(frame.navigation.current == .settings(.models))
    #expect(listed.main.name == RecordText("Claude Opus 5.6"))
    #expect(listed.backup?.name == RecordText("Qwen4 35B"))
    #expect(listed.accounts.map(\.name) == ["anthropic", "openai", "chatgpt"])
    #expect(listed.canAdd == [.google, .openrouter])
    #expect(
        listed.onThisMac.map(\.name) == [
            RecordText("Gemma 4 31B"), RecordText("Example Embed 1B"), RecordText("Qwen4 35B"),
            RecordText("Example 9B"), RecordText("Example 24B"),
        ])
    #expect(!listed.macNotRead)
}

@MainActor @Test func withNoAccountTheModelsPageHasNoBackup() throws {
    let (listed, _) = try models("SetModelsLocal")
    #expect(listed.main.name == RecordText("Qwen4 35B"))
    #expect(listed.backup == nil)
    #expect(listed.accounts.isEmpty)
}

@MainActor @Test func theModelsPageHasThePlanSignedInAndTheSheetOffersIt() throws {
    let (signedIn, _) = try models("SetModels")
    #expect(signedIn.accounts.last(where: \.isPlan)?.isRejected == false)
    #expect(!signedIn.offersPlan)
    #expect(try models("SetModels.addingAccount").0.offersPlan)
}

@MainActor @Test func theAddAnAccountSheetsPictureHasProvidersToFind() throws {
    let frame = try frame("SetModels.findingProvider")
    let read = frame.source.loader.state(
        Calls.modelOtherProviders, ModelOtherProvidersParams())
    guard case .loaded(let answer) = read else {
        Issue.record("the providers read as \(read)")
        return
    }
    // What the picture has in the search box.
    #expect(providersFound("ai", in: answer.providers).map(\.label) == ["Mistral", "xAI", "Z.AI"])
}

@MainActor @Test func theAddAModelSheetsPictureHasWhatASearchFound() throws {
    let frame = try frame("SetModels.addingModel")
    let state = modelAddState(
        frame.source.loader.state(Calls.modelSearch, ModelSearchParams(words: "")),
        downloads: frame.source.loader.state(Calls.modelDownloads, .init()),
        file: .ready, state: frame.state, facts: frame.source.store.facts)
    guard case .listed(let rows) = state.found else {
        Issue.record("the sheet drew \(state.found)")
        return
    }
    #expect(rows.map(\.why) == [nil, "Downloading", "On this Mac", nil, "Too big for this Mac"])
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
    #expect(state.shown == .tool(.named(RecordText("Calendar add private event"))))
}

@MainActor @Test func usageShowsWhatIsPickedAndMoneyOnlyWithAPaidModel() throws {
    let week = try usage("SetUsage")
    #expect(week.total == "$1.73")
    #expect(week.totalNote == "5 h 49 min of work")
    #expect(week.bars.count == 7)
    #expect(week.showEveryRow == "Show all 10")
    let day = try usage("SetUsage.oneDay")
    #expect(day.daysName == "Today")
    #expect(day.total == "$0.18")
    #expect(day.bars.filter { !$0.isPale }.map(\.name) == ["Today"])
    let folders = try usage("SetUsage.byFolder")
    #expect(folders.rows.count == 4)
    let long = try usage("SetUsage.sixMonths")
    #expect(long.daysName == "Aug 1 to Jan 11")
    #expect(long.bars.map(\.name) == ["Aug", "Sep", "Oct", "Nov", "Dec", "Jan"])
    #expect(try usage("SetUsage.filter").total == "$0.31")
    #expect(try usage("SetUsage.calendar") == week)
    let local = try usage("SetUsageLocal")
    #expect(!local.showsMoney)
    #expect(local.total == "5 h 49 min")
}

@MainActor @Test func theLimitsPageHasTwoOfFiveSet() throws {
    let loader = try frame("SetUsageLimits").source.loader
    let state = usageLimitsState(
        loader.state(Calls.usageLimits, .init()), models: loader.state(Calls.modelList, .init()),
        change: .yes)
    guard case .read(let read) = state else {
        Issue.record("SetUsageLimits drew \(state)")
        return
    }
    #expect(read.day.map(\.words) == ["$3.00", "No limit"])
    #expect(read.run.map(\.words) == ["No limit", "20 min", "No limit"])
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
    #expect(times == ["2:15 PM", "1:25 PM", "1:00 PM", "10:12 AM", "7:31 AM"])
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
            version: services.appVersion, working: frame.source.store.status?.working ?? []),
        switches: services.switches, presses: presses)
    #expect(state.zone.shown == .named(RecordText("Europe/London")))
    #expect(state.showInMenuBar)
    #expect(!state.notifyMe)
}

@MainActor @Test func generalWaitsToUpdateWhileAChatRuns() throws {
    let frame = try frame("SetGeneral.waiting")
    let services = frame.services
    let presses = SetGeneralPresses(
        acts: nil, steps: services.steps, source: services.stepSource,
        switches: services.switches, alerting: services.alerting)
    let state = setGeneralState(
        SetGeneralInputs(
            state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
            facts: frame.source.store.facts, macZone: frame.macZone(),
            version: services.appVersion, working: frame.source.store.status?.working ?? []),
        switches: services.switches, presses: presses)
    #expect(state.updateWaits == "Can't update while a chat is running")
}

@MainActor @Test func developerShowsTheViewerAnsweringAndOpensNothingInAPicture() throws {
    let frame = try frame("SetDeveloper")
    let services = frame.services
    let state = setDeveloperState(
        state: frame.state, settings: frame.source.loader.state(Calls.settingsGet, .init()),
        facts: frame.source.store.facts, developerOpens: true, modelTestOpens: true,
        switches: services.switches,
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
        presses: SetPermissionsPresses(acts: nil))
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

@MainActor @Test func secretsListEverySecretAndTheFormOpensOnTheOneNamed() throws {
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

@MainActor @Test func theModelsPagePicturesHaveATestRunningAndItsResults() throws {
    let running = try models("SetModels.testing").0.onThisMac.compactMap(\.test?.progress)
    #expect(running == ["Testing, 8 of 20"])
    let weak = try models("SetModels.menu").0.onThisMac.compactMap(\.test?.note)
    #expect(weak == ["Made up 3 of 20 answers"])
}

@MainActor @Test func theDeletedPageAndItsRowReadTheSameList() throws {
    let page = try frame("Deleted")
    #expect(page.navigation.current == .settings(.deleted))
    let state = deletedState(
        DeletedInputs(
            state: page.state, list: page.source.loader.state(Calls.deletedList, .init()),
            facts: page.source.store.facts, now: page.now(), zone: page.zone),
        presses: DeletedPresses(acts: nil))
    guard case .listed(let rows) = state.rows else {
        Issue.record("Deleted drew \(state.rows)")
        return
    }
    #expect(
        rows.map(\.thing.thingKind) == [
            .chat, .chat, .artifact, .fact, .folder, .job, .skill,
        ])
    let general = try frame("SetGeneral")
    guard case .loaded(let counted) = general.source.loader.state(Calls.deletedList, .init()) else {
        Issue.record("SetGeneral has no list of deleted things")
        return
    }
    #expect(counted.things.count == rows.count)
}
