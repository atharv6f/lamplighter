// Which picks send a chat to a paid model, and whom the page then says it is
// sent to.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let local = ModelsMadeUp.local
private let paid = ModelsMadeUp.paid

private func anthropic(_ model: String? = "paid") -> ModelProvider {
    ModelsMadeUp.provider(
        "anthropic",
        [ProviderModel(name: "made-up-2", label: "Made-Up Paid 2", window: 200_000, model: model)])
}

private let both = ModelsMadeUp.sources(
    ModelsMadeUp.models([paid, local], main: "paid"), providers: [anthropic()])

@Test func aPaidModelIsNamedWithWhoseItIs() throws {
    let picked = try #require(paidModel(.named("paid"), both))
    #expect(
        picked == PaidModel(model: RecordText("Made-Up Paid 2"), account: .words("Anthropic")))
    #expect(
        said(SendingWords.wholeChat(to: picked)) == "The whole chat will be sent to Anthropic.")
    #expect(said(SendingWords.willBeSent(to: picked)) == " will be sent to Anthropic.")
    #expect(
        said(SendingWords.whatTheJobRead(to: picked))
            == "What this job has read and written will be sent to Anthropic.")
}

@Test func aPaidModelNotYetInTheSettingsIsOneToo() {
    let new = ModelsMadeUp.sources(
        ModelsMadeUp.models([local], main: "local"), providers: [anthropic(nil)])
    #expect(
        paidModel(.ofAccount("anthropic", "made-up-2"), new)
            == PaidModel(model: RecordText("Made-Up Paid 2"), account: .words("Anthropic")))
}

@Test func aModelOnThisMacSendsNothing() {
    #expect(paidModel(.named("local"), both) == nil)
    #expect(paidModel(.onThisMac(.ollama, "found"), both) == nil)
    #expect(paidModel(.none, both) == nil)
}

@Test func aPaidModelOfNoAccountStillSaysThatTheWordsAreSent() throws {
    // As for one written into the settings by hand.
    let byHand = ModelsMadeUp.sources(ModelsMadeUp.models([paid, local], main: "paid"))
    let picked = try #require(paidModel(.named("paid"), byHand))
    #expect(picked.account == nil)
    #expect(
        said(SendingWords.wholeChat(to: picked))
            == "The whole chat will be sent to the paid model's company.")
}

@Test func whatANewChatStartsOnIsItsOwnModelAndElseTheMainOne() {
    #expect(both.first(own: nil)?.name == "paid")
    #expect(both.first(own: "local")?.name == "local")
    #expect(both.first(own: "gone")?.name == "paid")
}
