// What the set-up says of a model, by how much memory this Mac has.

import LinkRecords
import TestKit
import Testing

@testable import Core

private let gigabyte = 1024 * 1024 * 1024

private func suggested(_ memory: Int, size: Int = 36_083_870_240, here: Bool = false)
    -> ModelSuggestionPage?
{
    let model = SuggestedModel(
        short: "Made-Up", label: "Made-Up 9B", repo: "made-up/a", file: "a.gguf",
        name: "made-up/a.gguf", sizeBytes: size, here: here)
    return modelSuggestion(
        .loaded(
            ModelSuggestReturns(
                memoryBytes: memory * gigabyte, leastMemoryBytes: 16 * gigabyte,
                suggested: memory < 16 ? nil : model, atPos: 2)), state: .serving
    ).page
}

@Test func aLargeMacIsToldWhatItWouldUse() {
    let page = suggested(48)
    #expect(
        readAloud(page?.says ?? [])
            == "I'd use Made-Up. It's free, and your chats stay on this Mac.")
    #expect(readAloud(page?.detail ?? []) == "It's a 36 GB download.")
    #expect(readAloud(page?.take ?? []) == "Download Made-Up")
}

@Test func aSmallerMacIsToldWhatFitsAndWhatIsSmarter() {
    let page = suggested(16, size: 6_000_000_000)
    #expect(readAloud(page?.says ?? []) == "16 GB of memory?\nThat's adorable.")
    #expect(
        readAloud(page?.detail ?? [])
            == "Made-Up fits, and it's a 6 GB download.\nChatGPT or an API key would be smarter.")
    #expect(page?.model != nil)
}

@Test func aMacWithTooLittleMemoryIsOfferedNoDownload() {
    let page = suggested(8)
    #expect(page?.model == nil && page?.take == nil)
    #expect(
        readAloud(page?.detail ?? [])
            == "It has 8 GB of memory, and a good model needs 16. "
            + "Use ChatGPT or an API key instead.")
}

@Test func aModelThatIsHereIsUsedAndNotDownloadedAgain() {
    #expect(readAloud(suggested(64, here: true)?.take ?? []) == "Use Made-Up")
    #expect(readAloud(suggested(64, here: true)?.detail ?? []) == "It's already on this Mac.")
    let small = readAloud(suggested(16, here: true)?.detail ?? [])
    #expect(small.contains("it's already here"))
}

@Test func whereNothingCanBeDownloadedTheOtherWaysAreLeft() {
    let none = ModelSuggestReturns(
        memoryBytes: 64 * gigabyte, leastMemoryBytes: 16 * gigabyte, suggested: nil, atPos: 2)
    #expect(modelSuggestion(.loaded(none), state: .serving) == .notHere)
    #expect(modelSuggestion(.loaded(none), state: .serving).page?.model == nil)
    #expect(modelSuggestion(.loading, state: .serving) == .looking)
    #expect(modelSuggestion(.failed(.noAnswer), state: .serving) == .couldNotRead)
    #expect(modelSuggestion(.failed(.notLinked), state: .connecting) == .looking)
}
