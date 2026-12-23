// Adding a model: what each found model says, that words are looked for only
// once typing stops, the download that a press starts, and a file the owner
// has already.

import LinkRecords
import TestKit
import Testing
import Words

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
        file: .ready, state: .serving, facts: ModelsMadeUp.facts)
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

@Test func aSearchThatFindsNothingSaysWhyALinkGaveNone() {
    let said: [(LinkProblem?, AppWords)] = [
        (nil, "No models found"),
        (.noGguf, "This model has no GGUF version, so it can't run on this Mac"),
        (.notChat, "Not a chat model"),
        (.noSuch, "No model at this link"),
        // A reason from a newer service.
        (LinkProblem(rawValue: "made_up"), "No models found"),
    ]
    for (problem, words) in said {
        let state = modelAddState(
            .loaded(ModelSearchReturns(offers: [], whyNone: problem, atPos: 2)),
            downloads: noDownloads, file: .ready, state: .serving, facts: ModelsMadeUp.facts)
        #expect(state.found == .nothing(words))
    }
}

@Test func theSheetSaysWhereTheSearchIs() {
    func state(_ search: ReadState<ModelSearchReturns>, _ watcher: WatcherState = .serving)
        -> ModelAddState
    {
        modelAddState(
            search, downloads: noDownloads, file: .adding, state: watcher, facts: ModelsMadeUp.facts
        )
    }
    #expect(state(.notAsked).found == .looking)
    #expect(state(.loading).found == .looking)
    #expect(state(.failed(.noAnswer)).found == .couldNotLook)
    #expect(state(.loading).mayDownload)
    #expect(!state(.loading, .catchingUp).mayDownload)
    #expect(state(.loading).file == .adding)
}

@MainActor @Test func wordsAreLookedForOnlyOnceTypingStops() {
    let presses = ModelAddPresses(acts: nil, steps: nil, source: .main)
    presses.typed = "made up"
    #expect(presses.asked.isEmpty)
    presses.stoppedTyping()
    #expect(presses.asked == "made up")
}

@MainActor @Test(.timeLimit(.minutes(1))) func downloadNamesTheFileAndSaysWhetherItStarted() async {
    let rig = ActRig(capabilities: ["link", "models"])
    let farEnd = await rig.link.connect()
    let presses = ModelAddPresses(acts: rig.runner, steps: nil, source: .main)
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

// A model file the owner has already.

@MainActor private func filePresses(_ steps: SettingsStepRig) -> ModelAddPresses {
    ModelAddPresses(acts: nil, steps: steps.runner, source: .main)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPickedFileIsAddedByItsPath() async {
    let steps = SettingsStepRig(output(#"{"ok": true, "name": "/kept/made.gguf"}"# + "\n"))
    let presses = filePresses(steps)
    #expect(presses.fileStage(.serving) == .ready)
    #expect(await presses.add(file: "/Users/made-up/Downloads/made.gguf"))
    #expect(
        await steps.argumentLists == [["models", "add", "/Users/made-up/Downloads/made.gguf"]])
    #expect(presses.added == "/kept/made.gguf")
    #expect(presses.fileStage(.serving) == .ready)
    // A later file that was not added is not mistaken for this one.
    #expect(await presses.add(file: "up.gguf") == false)
    #expect(presses.added == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileThatWasNotAddedSaysWhy() async {
    let words: [(String, StepSaying)] = [
        ("not_a_model", .words("Not a chat model")),
        ("no_space", .words("Not enough disk space")),
        ("no_tools", .words("Can't use tools")),
        ("made_up", .message(RecordText("Made up."))),
    ]
    for (reason, said) in words {
        let line = #"{"ok": false, "reason": "\#(reason)", "message": "Made up."}"# + "\n"
        let presses = filePresses(SettingsStepRig(output(line)))
        #expect(await presses.add(file: "/made/up.gguf") == false)
        #expect(presses.fileStage(.serving) == .failed(said))
        #expect(presses.added == nil)
    }
    // A step that did not run says so too.
    let presses = filePresses(SettingsStepRig(output("")))
    #expect(await presses.add(file: "up.gguf") == false)
    #expect(
        presses.fileStage(.serving)
            == .failed(.words("This name cannot be passed to a command")))
}

@MainActor @Test(.timeLimit(.minutes(1))) func cancelStopsTheCopyAndIsNoFailure() async {
    let steps = SettingsStepRig(.hangs)
    let presses = filePresses(steps)
    async let added = presses.add(file: "/made/up.gguf")
    while await steps.commands.starts.isEmpty { await Task.yield() }
    #expect(presses.fileStage(.serving) == .adding)
    while presses.fileStage(.serving) == .adding {
        await presses.cancelFile()
        await Task.yield()
    }
    #expect(await added == false)
    #expect(presses.fileStage(.serving) == .ready)
}

@MainActor @Test func aPageOfAnotherSourceTakesNoFile() {
    let presses = ModelAddPresses(acts: nil, steps: nil, source: .reader)
    #expect(presses.fileStage(.serving) == .leftOut)
}
