// The model on this Mac that chats or jobs miss, read from the models' list:
// since when, and what becomes of the work without it.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let since = Time(Date(timeIntervalSince1970: 1_796_824_320))

private func json(_ value: some Encodable) -> Json {
    (try? JSONDecoder().decode(Json.self, from: JSONEncoder().encode(value))) ?? .null
}

private func models(
    _ models: [Model], main: String?, backup: String? = nil, privately: String? = nil
) -> HeldAnswer {
    let answer = ModelListReturns(
        models: models, routes: [:], main: main, backup: backup, private: privately,
        movedUp: 0, rev: Rev(rawValue: "a"), atPos: 3)
    return HeldAnswer(method: "model.list", params: [:], answer: .result(json(answer)))
}

private let paid = Model(name: "paid", onThisMac: false, priced: true, keySet: true)
private let down = Model(name: "local", onThisMac: true, priced: false, up: false, downSince: since)

@MainActor @Test func aModelOnThisMacThatDoesNotAnswerIsDownSinceItsTime() {
    let rig = LoaderRig()
    rig.loader.holdAnswers([
        models([paid, down], main: "local", backup: "paid", privately: "local")
    ])
    #expect(rig.loader.modelDown == ModelDown(since: since, work: .privateWaits(restOn: .paid)))
    rig.loader.holdAnswers([models([down], main: "local", privately: "local")])
    #expect(rig.loader.modelDown == ModelDown(since: since, work: .stops))
}

@MainActor @Test func aModelAnAppOfTheOwnersRunsIsTheirsToStart() {
    func ownersApp(of app: ModelApp?) -> ModelApp? {
        let rig = LoaderRig()
        let down = Model(
            name: "local", onThisMac: true, priced: false, up: false, downSince: since, app: app)
        rig.loader.holdAnswers([models([down], main: "local", privately: "local")])
        return rig.loader.modelDown?.ownersApp
    }
    #expect(ownersApp(of: .ollama) == .ollama)
    #expect(ownersApp(of: .llamaCpp) == .llamaCpp)
    // Lamplighter runs these two itself.
    #expect(ownersApp(of: .lamplighter) == nil)
    #expect(ownersApp(of: nil) == nil)
}

@MainActor @Test func aModelThatAnswersOrIsNotOnThisMacIsNotDown() {
    let rig = LoaderRig()
    #expect(rig.loader.modelDown == nil)
    // "up" decides, even beside a time left from before.
    let up = Model(name: "local", onThisMac: true, priced: false, up: true, downSince: since)
    rig.loader.holdAnswers([models([paid, up], main: "local", backup: "paid", privately: "local")])
    #expect(rig.loader.modelDown == nil)
    // A paid model has no "up"; only one on this Mac is a server here.
    let offMac = Model(name: "far", onThisMac: false, priced: true, up: false, downSince: since)
    rig.loader.holdAnswers([models([offMac], main: "far")])
    #expect(rig.loader.modelDown == nil)
}

@MainActor @Test func aModelThatNoWorkStartsOnIsNotDown() {
    let rig = LoaderRig()
    let up = Model(name: "second", onThisMac: true, priced: false, up: true)
    // A backup, and one that is only in the settings.
    rig.loader.holdAnswers([
        models([up, down], main: "second", backup: "local", privately: "second")
    ])
    #expect(rig.loader.modelDown == nil)
    rig.loader.holdAnswers([models([down, up], main: "second", privately: "second")])
    #expect(rig.loader.modelDown == nil)
}

@MainActor @Test func aDownModelsWorkIsDoneByTheOneThatAnswers() {
    func work(_ listed: [Model], main: String, backup: String?, privately: String)
        -> WorkWithoutIt?
    {
        let rig = LoaderRig()
        rig.loader.holdAnswers([
            models(listed, main: main, backup: backup, privately: privately)
        ])
        return rig.loader.modelDown?.work
    }
    let up = Model(name: "second", onThisMac: true, priced: false, up: true)
    #expect(
        work([down, up], main: "second", backup: nil, privately: "local")
            == .privateWaits(restOn: .onThisMac))
    #expect(
        work([down, up], main: "local", backup: "second", privately: "second")
            == .goesTo(.onThisMac))
    #expect(
        work([down, up, paid], main: "local", backup: "paid", privately: "second")
            == .goesTo(.paid))
    let away = Model(
        name: "second", onThisMac: true, priced: false, up: false, downSince: since)
    #expect(
        work([down, away], main: "local", backup: "second", privately: "local") == .stops)
}
