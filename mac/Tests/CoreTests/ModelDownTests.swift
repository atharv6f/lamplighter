// The model on this Mac that chats or jobs miss, read from the models' list:
// since when, and what becomes of the work without it.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let since = Time(Date(timeIntervalSince1970: 1_796_824_320))

private func json(_ value: some Encodable) -> Json {
    (try? JSONDecoder().decode(Json.self, from: JSONEncoder().encode(value))) ?? .null
}

/// The models as the service lists them, with the one each kind of work
/// starts on by itself, and the one it starts on now.
private func models(
    _ models: [Model], main: String, backup: String? = nil, privately: String? = nil,
    now: String? = nil, privateNow: String? = nil
) -> HeldAnswer {
    let answer = ModelListReturns(
        models: models, routes: [:], main: main, backup: backup, private: privately,
        answersNow: now, privateNow: privateNow, movedUp: 0, rev: Rev(rawValue: "a"), atPos: 3)
    return HeldAnswer(method: "model.list", params: [:], answer: .result(json(answer)))
}

private let paid = Model(name: "paid", onThisMac: false, priced: true, keySet: true, thinking: [])
private let down = Model(
    name: "local", onThisMac: true, priced: false, up: false, downSince: since, thinking: [])

private let second = Model(
    name: "second", onThisMac: true, priced: false, up: true, thinking: [])

@MainActor private func down(_ answer: HeldAnswer, keptHere: Bool = false) -> ModelDown? {
    let rig = LoaderRig()
    rig.store.status = MadeUp.status(with: [
        "state": .string("serving"), "keep_here": .bool(keptHere),
    ])
    rig.loader.holdAnswers([answer])
    return rig.loader.modelDown
}

@MainActor @Test func aModelOnThisMacThatDoesNotAnswerIsDownSinceItsTime() {
    let withPaid = models(
        [paid, down], main: "local", backup: "paid", privately: "local")
    #expect(down(withPaid) == ModelDown(since: since, work: .waitsOnThisMac))
    let alone = models([down], main: "local", privately: "local")
    #expect(down(alone) == ModelDown(since: since, work: .stops))
}

@MainActor @Test func aModelAnAppOfTheOwnersRunsIsTheirsToStart() {
    func ownersApp(of app: ModelApp?) -> ModelApp? {
        let away = Model(
            name: "local", onThisMac: true, priced: false, up: false, downSince: since,
            thinking: [], app: app)
        return down(models([away], main: "local", privately: "local"))?.ownersApp
    }
    #expect(ownersApp(of: .ollama) == .ollama)
    #expect(ownersApp(of: .llamaCpp) == .llamaCpp)
    // Lamplighter runs these two itself.
    #expect(ownersApp(of: .lamplighter) == nil)
    #expect(ownersApp(of: nil) == nil)
}

@MainActor @Test func aModelThatAnswersOrIsNotOnThisMacIsNotDown() {
    #expect(LoaderRig().loader.modelDown == nil)
    // "up" decides, even beside a time left from before.
    let up = Model(
        name: "local", onThisMac: true, priced: false, up: true, downSince: since, thinking: [])
    #expect(down(models([up], main: "local", privately: "local")) == nil)
    // A paid model has no "up"; only one on this Mac is a server here.
    let offMac = Model(
        name: "far", onThisMac: false, priced: true, up: false, downSince: since, thinking: [])
    #expect(down(models([offMac], main: "far")) == nil)
}

@MainActor @Test func aModelThatNoWorkStartsOnIsNotDown() {
    func onSecond(backup: String?) -> HeldAnswer {
        models(
            [down, second], main: "second", backup: backup, privately: "second", now: "second",
            privateNow: "second")
    }
    #expect(down(onSecond(backup: "local")) == nil)
    // One that is only in the settings.
    #expect(down(onSecond(backup: nil)) == nil)
}

@MainActor @Test func aDownModelsWorkIsDoneByAnotherOnThisMacOrWaits() {
    let all = [down, second, paid]
    // Another model here goes on with what the main one would do.
    let secondHere = models(
        all, main: "local", backup: "second", privately: "local", now: "second",
        privateNow: "second")
    #expect(down(secondHere)?.work == .goesToAnother)
    // The main model is a paid one, and only what is kept here waits.
    let paidMain = models(all, main: "paid", privately: "local", now: "paid")
    #expect(down(paidMain)?.work == .waitsOnThisMac)
    // What starts here doesn't move to the paid backup by itself, and a chat
    // set to the paid model goes on.
    let paidBackup = models([down, paid], main: "local", backup: "paid", privately: "local")
    #expect(down(paidBackup)?.work == .waitsOnThisMac)
    let noKey = Model(name: "paid", onThisMac: false, priced: true, keySet: false, thinking: [])
    let keyless = models([down, noKey], main: "local", backup: "paid", privately: "local")
    #expect(down(keyless)?.work == .stops)
}

@MainActor @Test func whileAllWorkIsKeptHereItStartsWhereAKeptChatDoes() {
    let paidMain = models([down, paid], main: "paid", privately: "local", now: "paid")
    #expect(down(paidMain)?.work == .waitsOnThisMac)
    #expect(down(paidMain, keptHere: true)?.work == .stops)
    let secondIsKept = models(
        [down, second, paid], main: "paid", privately: "second", now: "paid",
        privateNow: "second")
    #expect(down(secondIsKept, keptHere: true) == nil)
}
