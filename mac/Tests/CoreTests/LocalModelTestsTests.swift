// The test of a model on this Mac: what its row says while it runs and after,
// what the lists of models say of a weak one, the sheet of its results, and
// the acts that start and stop it.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let small = ModelOnThisMac(app: .ollama, name: "a")
private let models = ModelsMadeUp.models([ModelsMadeUp.local], main: "local")
private let offered = AppOnThisMac(
    app: .ollama, state: .ready,
    models: [
        AppModel(name: "a", label: "Fits 7B", canDelete: false),
        AppModel(name: "b", label: "Tiny 2B", unfit: .noTools, canDelete: false),
    ])

@MainActor private func page(
    _ tests: [LocalModelTest], watcher: WatcherState = .serving,
    presses: SetModelsPresses? = nil, models: ModelListReturns = models
) -> SetModelsListed? {
    let state = setModelsState(
        SetModelsInputs(
            state: watcher, facts: ModelsMadeUp.facts, models: .loaded(models),
            providers: .loaded(
                ModelProvidersReturns(providers: [], rev: ModelsMadeUp.rev, atPos: 2)),
            secrets: .loaded(SecretListReturns(secrets: [], rev: ModelsMadeUp.rev, atPos: 2)),
            apps: .loaded(
                ModelOnAppsReturns(apps: [offered], rev: ModelsMadeUp.rev, atPos: 2)),
            downloads: .loaded(
                ModelDownloadsReturns(downloads: [], rev: ModelsMadeUp.rev, atPos: 2)),
            tests: ModelsMadeUp.tests(tests)),
        presses: presses ?? SetModelsPresses(acts: nil, steps: nil, source: .main))
    guard case .listed(let listed) = state else { return nil }
    return listed
}

@MainActor private func line(_ test: LocalModelTest?) throws -> LocalModelTestLine {
    let listed = try #require(page(test.map { [$0] } ?? []))
    return try #require(listed.onThisMac[0].test)
}

@MainActor @Test func aRunningTestSaysHowFarItIs() throws {
    #expect(try line(ModelsMadeUp.test(.waiting)).progress == "Waiting to test")
    let running = try line(ModelsMadeUp.test(.testing, done: 8))
    #expect(running.progress == "Testing, 8 of 20")
    #expect(!running.hasResults && running.note == nil)
    // What the last test showed is not said beside a new one.
    let again = try line(
        ModelsMadeUp.test(.testing, done: 1, weakness: .makesUp, answers: [.madeUp]))
    #expect(again.note == nil && again.hasResults)
}

@MainActor @Test func onlyAWeakModelOrAFailedTestIsSpokenOf() throws {
    #expect(try line(nil).note == nil)
    #expect(try line(ModelsMadeUp.test(.tested, answers: [.found, .found])).note == nil)
    #expect(try line(ModelsMadeUp.test(.stopped)).note == nil)
    let made = ModelsMadeUp.test(
        .tested, weakness: .makesUp, answers: [.madeUp, .found, .madeUp, .notKnown])
    #expect(try line(made).note == "Made up 2 of 4 answers")
    let few = ModelsMadeUp.test(
        .tested, weakness: .findsFew, answers: [.notKnown, .found, .notKnown])
    #expect(try line(few).note == "Looked up 1 of 3 answers")
    #expect(try line(ModelsMadeUp.test(.failed)).note == "Couldn't test this model")
    let unknown = ModelsMadeUp.test(
        .tested, weakness: ModelWeakness(rawValue: "made_up"), answers: [.found])
    #expect(try line(unknown).note == nil)
}

/// A model on this Mac that no app of the owner's has.
private let served = ModelOnThisMac(app: .lamplighter, name: "local")

@MainActor @Test func aModelThatCannotBeUsedOrWhoseAppIsClosedIsNotTested() throws {
    let listed = try #require(page([]))
    #expect(listed.onThisMac.map { $0.test?.model } == [small, nil, served])
    let ofApp = Model(
        name: "ofApp", label: "Made-Up 4B", onThisMac: true, priced: false, up: false, thinking: [],
        app: .lmStudio)
    let closed = try #require(page([], models: ModelsMadeUp.models([ofApp], main: "ofApp")))
    #expect(closed.onThisMac.map { $0.test?.model } == [small, nil, nil])
    let away = try #require(page([], watcher: .catchingUp))
    #expect(away.onThisMac[0].test?.mayPress == false)
}

@MainActor @Test func aModelThatNoAppHasIsTestedWhileItsServerRuns() throws {
    let weak = ModelsMadeUp.test(
        .tested, app: .lamplighter, name: "local", weakness: .makesUp, answers: [.madeUp])
    let up = try #require(page([weak])?.onThisMac.last?.test)
    #expect(up.mayPress && up.note == "Made up 1 of 1 answers")
    let stopped = Model(
        name: "local", label: "Made-Up Local 9B", onThisMac: true, priced: false, up: false,
        thinking: [])
    let down = page([weak], models: ModelsMadeUp.models([stopped], main: "local"))
    #expect(down?.onThisMac.last?.test?.mayPress == false)
    let sources = ModelsMadeUp.sources(models, apps: [], tests: [weak])
    let list = modelPickList(for: .main, from: sources, typed: "")
    #expect(list.groups.flatMap(\.rows).map(\.weak) == ["Made up 1 of 1 answers"])
}

@MainActor @Test func theListsOfModelsSayWhatAWeakOneDid() {
    let weak = ModelsMadeUp.test(.tested, weakness: .makesUp, answers: [.madeUp, .found])
    let other = ModelsMadeUp.test(.failed, name: "b")
    let sources = ModelsMadeUp.sources(models, apps: [offered], tests: [weak, other])
    let list = modelPickList(for: .main, from: sources, typed: "")
    #expect(list.groups.flatMap(\.rows).map(\.weak) == ["Made up 1 of 2 answers", nil])
}

@MainActor @Test func theResultsHaveTheMadeUpAnswersFirst() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    let test = ModelsMadeUp.test(
        .tested, answers: [.found, .notKnown, .madeUp, .found, .madeUp])
    #expect(page([test], presses: presses)?.testResults == nil)
    presses.openTest(of: small)
    let shown = try #require(page([test], presses: presses)?.testResults)
    #expect(shown.name == RecordText("Fits 7B"))
    #expect(
        shown.about
            == "5 questions it can't answer without searching. Nothing left this Mac.")
    #expect(shown.counts.map(\.count) == ["2", "1", "2"])
    #expect(shown.counts.map(\.how) == ["Looked up", "Didn't know", "Made up"])
    #expect(
        shown.answers.map(\.question)
            == [3, 5, 2, 1, 4].map { RecordText("Question \($0)?") })
    #expect(
        shown.answers.prefix(3).map(\.reply) == [RecordText("Reply 3"), RecordText("Reply 5"), nil])
    #expect(shown.answers[0].right == RecordText("Right 3"))
    #expect(shown.answers[0].how == "Made up")
    #expect(shown.mayTestAgain)
    presses.closeTest()
    #expect(page([test], presses: presses)?.testResults == nil)
}

@MainActor @Test func noSecondTestStartsBesideARunningOne() throws {
    let presses = SetModelsPresses(acts: nil, steps: nil, source: .main)
    presses.openTest(of: small)
    let running = ModelsMadeUp.test(.testing, answers: [.found])
    #expect(page([running], presses: presses)?.testResults?.mayTestAgain == false)
    let ended = ModelsMadeUp.test(.tested, answers: [.found])
    #expect(
        page([ended], watcher: .catchingUp, presses: presses)?.testResults?.mayTestAgain == false)
}
