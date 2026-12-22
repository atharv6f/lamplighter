// When the Private switch is drawn: only where it changes which model
// answers. Which model answers while it is on, and what the card says before
// it is turned off.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let local = ModelsMadeUp.local
private let paid = ModelsMadeUp.paid
private let ollama = AppOnThisMac(
    app: .ollama, state: .ready,
    models: [
        AppModel(name: "no-tools", label: "No Tools 3B", unfit: .noTools, canDelete: false),
        AppModel(name: "found", label: "Found 12B", canDelete: false),
    ])

private func anthropic(_ model: String) -> ModelProvider {
    ModelsMadeUp.provider(
        "anthropic", [ProviderModel(name: "made-up-2", label: "Made-Up Paid 2", model: model)])
}

@Test func aPaidMainModelAndOneOnThisMacOfferPrivate() throws {
    let offer = try #require(
        privateOffer(
            ModelsMadeUp.sources(
                ModelsMadeUp.models([paid, local], main: "paid", forPrivate: "local"),
                providers: [anthropic("paid")])))
    #expect(offer.model == RecordText("Made-Up Local 9B"))
    #expect(offer.toSet == nil)
    #expect(
        offer.whenOff
            == PrivateOff(
                model: RecordText("Made-Up Paid 2"), account: .words("Anthropic"),
                onlyAsBackup: false))
    #expect(said(PrivateWords.sent(offer.whenOff)) == "The whole chat will be sent to Anthropic.")
}

@Test func withOnlyModelsOnThisMacPrivateChangesNothing() {
    let onlyHere = ModelsMadeUp.models([local], main: "local", forPrivate: "local")
    #expect(privateOffer(ModelsMadeUp.sources(onlyHere)) == nil)
    // A paid model that is in the settings and used for nothing never answers.
    let unused = ModelsMadeUp.models([local, paid], main: "local", forPrivate: "local")
    #expect(privateOffer(ModelsMadeUp.sources(unused)) == nil)
    // Nor does one with no key.
    let noKey = Model(name: "paid", onThisMac: false, priced: true, keySet: false)
    let keyless = ModelsMadeUp.models([noKey, local], main: "paid", forPrivate: "local")
    #expect(privateOffer(ModelsMadeUp.sources(keyless)) == nil)
}

@Test func aPaidBackupIsSentTheChatOnlyWhenTheMainModelCannotFinish() throws {
    let offer = try #require(
        privateOffer(
            ModelsMadeUp.sources(
                ModelsMadeUp.models(
                    [local, paid], main: "local", backup: "paid", forPrivate: "local"),
                providers: [anthropic("paid")])))
    #expect(offer.whenOff.onlyAsBackup)
    #expect(
        said(PrivateWords.sent(offer.whenOff))
            == "If the main model can't finish, the whole chat will be sent to Anthropic.")
}

@Test func aModelFoundOnThisMacIsOfferedBeforePrivateChatsHaveOne() throws {
    let models = ModelsMadeUp.models([paid], main: "paid")
    let offer = try #require(privateOffer(ModelsMadeUp.sources(models, apps: [ollama])))
    // The first that can be used, and not the one without tools.
    #expect(offer.model == RecordText("Found 12B"))
    #expect(offer.toSet == .onThisMac(.ollama, "found"))
    // No account lists it, as for a model written into the settings by hand.
    #expect(offer.whenOff.account == nil)
    #expect(
        said(PrivateWords.sent(offer.whenOff))
            == "The whole chat will be sent to the paid model's company.")
}

@Test func aPrivateModelThatIsNotHereIsReplacedByOneThatIs() throws {
    let gone = Model(name: "gone", onThisMac: true, priced: false, here: false)
    let models = ModelsMadeUp.models([paid, gone], main: "paid", forPrivate: "gone")
    let offer = try #require(privateOffer(ModelsMadeUp.sources(models, apps: [ollama])))
    #expect(offer.toSet == .onThisMac(.ollama, "found"))
}

@Test func withNoModelOnThisMacOnlyASwitchThatIsOnIsDrawn() throws {
    let models = ModelsMadeUp.models([paid], main: "paid")
    let offer = try #require(privateOffer(ModelsMadeUp.sources(models)))
    #expect(offer.model == nil)
    #expect(!offer.isDrawn(isOn: false))
    #expect(offer.isDrawn(isOn: true))
}

@Test func onlyAPlainChatAtRestCanBeTurned() throws {
    let offer = try #require(
        privateOffer(
            ModelsMadeUp.sources(
                ModelsMadeUp.models([paid, local], main: "paid", forPrivate: "local"))))
    let atRest = MadeUp.session("s1", with: ["state": .string("idle"), "private": .bool(true)])
    #expect(
        chatPrivateSwitch(atRest, offer: offer)
            == ChatPrivateSwitch(
                isOn: true, canTurn: true, using: RecordText("Made-Up Local 9B")))
    // The model under the message box is the private chats' own.
    let open = MadeUp.session("s1", with: ["state": .string("idle"), "private": .bool(false)])
    #expect(
        chatPrivateSwitch(open, offer: offer)
            == ChatPrivateSwitch(isOn: false, canTurn: true, using: nil))
    let busy = MadeUp.session("s1", with: ["state": .string("working")])
    #expect(chatPrivateSwitch(busy, offer: offer)?.canTurn == false)
    let job = MadeUp.session(
        "s1", with: ["state": .string("idle"), "session_kind": .string("job")])
    #expect(chatPrivateSwitch(job, offer: offer) == nil)
    #expect(chatPrivateSwitch(atRest, offer: nil) == nil)
}

@Test func privateChatsAreOfferedOnlyModelsOnThisMac() {
    let sources = ModelsMadeUp.sources(
        ModelsMadeUp.models([paid, local], main: "paid", forPrivate: "local"),
        providers: [anthropic("paid")], apps: [ollama],
        downloads: [ModelsMadeUp.download(.downloading)])
    let list = modelPickList(for: .private, from: sources, typed: "")
    #expect(names(list) == [["Found 12B", "Made-Up Local 9B", "Made-Up Coming 35B"]])
    #expect(list.groups[0].rows.map(\.isChosen) == [false, true, false])
}
