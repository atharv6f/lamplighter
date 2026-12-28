// The model on this Mac that does not answer, read from the models' list:
// since when, and whether it is the only model the routes use.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private let since = Time(Date(timeIntervalSince1970: 1_796_824_320))

private func json(_ value: some Encodable) -> Json {
    (try? JSONDecoder().decode(Json.self, from: JSONEncoder().encode(value))) ?? .null
}

private func models(_ models: [Model], choice: RouteChoice?) -> HeldAnswer {
    let answer = ModelListReturns(
        models: models, choice: choice, routes: [:], movedUp: 0, rev: Rev(rawValue: "a"),
        atPos: 3)
    return HeldAnswer(method: "model.list", params: [:], answer: .result(json(answer)))
}

private let paid = Model(name: "paid", onThisMac: false, priced: true, keySet: true, thinking: [])
private let down = Model(
    name: "local", onThisMac: true, priced: false, up: false, downSince: since, thinking: [])

@MainActor @Test func aModelOnThisMacThatDoesNotAnswerIsDownSinceItsTime() {
    let rig = LoaderRig()
    rig.loader.holdAnswers([models([paid, down], choice: .thisMacFirst)])
    #expect(rig.loader.modelDown == ModelDown(since: since, onlyModel: false))
    rig.loader.holdAnswers([models([down], choice: .thisMacOnly)])
    #expect(rig.loader.modelDown == ModelDown(since: since, onlyModel: true))
}

@MainActor @Test func aModelAnAppOfTheOwnersRunsIsTheirsToStart() {
    func ownersApp(of app: ModelApp?) -> ModelApp? {
        let rig = LoaderRig()
        let down = Model(
            name: "local", onThisMac: true, priced: false, up: false, downSince: since,
            thinking: [], app: app)
        rig.loader.holdAnswers([models([down], choice: .thisMacOnly)])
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
    let up = Model(
        name: "local", onThisMac: true, priced: false, up: true, downSince: since, thinking: [])
    rig.loader.holdAnswers([models([paid, up], choice: .thisMacFirst)])
    #expect(rig.loader.modelDown == nil)
    // A paid model has no "up"; only one on this Mac is a server here.
    let offMac = Model(
        name: "far", onThisMac: false, priced: true, up: false, downSince: since, thinking: [])
    rig.loader.holdAnswers([models([offMac], choice: .paidOnly)])
    #expect(rig.loader.modelDown == nil)
}
