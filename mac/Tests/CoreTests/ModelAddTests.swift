// Adding a model: what each found model says, that words are looked for only
// once typing stops, and the download that a press starts.

import LinkRecords
import TestKit
import Testing

@testable import Core

private func offer(
    _ name: String, unfit: UnfitReason? = nil, here: Bool = false
) -> ModelOffer {
    ModelOffer(
        repo: "made-up/\(name)", file: "\(name).gguf", name: name, label: "Made-Up \(name)",
        sizeBytes: 19_600_000_000, unfit: unfit, here: here)
}

private let noDownloads: ReadState<ModelDownloadsReturns> = .loading

private func found(
    _ offers: [ModelOffer], downloads: ReadState<ModelDownloadsReturns> = noDownloads
) -> [ModelAddRow] {
    let state = modelAddState(
        .loaded(ModelSearchReturns(offers: offers, atPos: 2)), downloads: downloads,
        state: .serving, facts: ModelsMadeUp.facts)
    if case .listed(let rows) = state.found { return rows }
    return []
}

@Test func aFoundModelSaysItsSizeOrWhyItCannotBeDownloaded() {
    let rows = found(
        [
            offer("fits"), offer("big", unfit: .tooBig), offer("here", here: true),
            offer("made-up/coming.gguf"), offer("odd", unfit: UnfitReason(rawValue: "made_up")),
        ],
        downloads: .loaded(
            ModelDownloadsReturns(
                downloads: [ModelsMadeUp.download(.downloading)], rev: ModelsMadeUp.rev, atPos: 2)))
    #expect(
        rows.map(\.why) == [
            nil, "Too big for this Mac", "On this Mac", "Downloading", "Can't be used",
        ])
    #expect(rows[0].name == RecordText("Made-Up fits"))
    #expect(rows[0].size == "20 GB")
    #expect(rows[0].repo == "made-up/fits")
    #expect(rows[0].file == "fits.gguf")
}

@Test func theSheetSaysWhereTheSearchIs() {
    func state(_ search: ReadState<ModelSearchReturns>, _ watcher: WatcherState = .serving)
        -> ModelAddState
    {
        modelAddState(
            search, downloads: noDownloads, state: watcher, facts: ModelsMadeUp.facts)
    }
    #expect(state(.notAsked).found == .looking)
    #expect(state(.loading).found == .looking)
    #expect(state(.failed(.noAnswer)).found == .couldNotLook)
    #expect(state(.loading).mayDownload)
    #expect(!state(.loading, .catchingUp).mayDownload)
}

@MainActor @Test func wordsAreLookedForOnlyOnceTypingStops() {
    let presses = ModelAddPresses(acts: nil)
    presses.typed = "made up"
    #expect(presses.asked.isEmpty)
    presses.stoppedTyping()
    #expect(presses.asked == "made up")
}

@MainActor @Test(.timeLimit(.minutes(1))) func downloadNamesTheFileAndSaysWhetherItStarted() async {
    let rig = ActRig(capabilities: ["link", "models"])
    let farEnd = await rig.link.connect()
    let presses = ModelAddPresses(acts: rig.runner)
    let row = found([offer("fits")])[0]
    async let started = presses.get(row)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("model.download"))
    guard case .object(let params) = line["params"] else {
        Issue.record("no params")
        return
    }
    #expect(params["repo"] == .string("made-up/fits"))
    #expect(params["file"] == .string("fits.gguf"))
    await farEnd.write(
        resultLine(callNumber(line), ModelDownloadReturns(name: "fits", atPos: 4)))
    #expect(await started)
    async let refused = presses.get(row)
    let second = await sentCall(farEnd)
    await farEnd.write(
        refusalLine(callNumber(second), kind: "invalid", reason: "no_space"))
    #expect(await refused == false)
}
