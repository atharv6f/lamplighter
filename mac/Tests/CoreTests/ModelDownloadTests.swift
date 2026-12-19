// The model on this Mac from the set-up: the plan read once before anything
// downloads, the download taking the plan's name and showing how much came,
// "Stop" ending it with no failure, and a failure kept for the screen. The
// model, its source and the paths are made up.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

private let home = "/Users/made-up"
private let checkout = "/Users/made-up/Lamplighter"
private let commandPath = "/Users/made-up/Lamplighter/.venv/bin/lamplighter"

private let madeUpPlan = Array(
    (#"{"ok": true, "name": "made-up-model", "repo": "made-up/model", "revision": "made-up", "#
        + #""files": [{"path": "one.gguf", "bytes": 100}, {"path": "two.gguf", "bytes": 100}], "#
        + #""bytes": 200, "free_bytes": 1000, "memory_bytes": 1000, "enough": true}"#).utf8)

/// A download the test feeds one event at a time.
private actor FedRun: LongRun {
    private var queued: [LongRunEvent] = []
    private var waiter: CheckedContinuation<LongRunEvent, Never>?
    private var ending: LongRunEvent?

    /// Whether the app is waiting for the next line.
    var waiting: Bool { waiter != nil }

    func give(_ line: String) {
        give(.line(Array(line.utf8)))
    }

    func give(_ event: LongRunEvent) {
        guard ending == nil else { return }
        if case .ended = event { ending = event }
        if let waiter {
            self.waiter = nil
            waiter.resume(returning: event)
        } else {
            queued.append(event)
        }
    }

    func next() async -> LongRunEvent {
        if !queued.isEmpty { return queued.removeFirst() }
        if let ending { return ending }
        // A test that runs out of time is cancelled: the download then ends,
        // so the test fails instead of waiting for ever.
        return await withTaskCancellationHandler {
            await withCheckedContinuation { waiter = $0 }
        } onCancel: {
            Task { await self.stop() }
        }
    }

    func closeInput() {}

    func stop() {
        give(.ended(.stopped, errorByteCount: 0))
    }
}

/// The command: its plan answers at once, and its download is fed by the
/// test.
private actor PlanThenDownload: CommandRunner {
    let plan: [UInt8]
    let download = FedRun()
    /// The words of each command run or started, in order.
    private(set) var ran: [[String]] = []
    private var startedOne = false

    init(plan: [UInt8]) {
        self.plan = plan
    }

    func run(_ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int) async
        -> ShortRun
    {
        ran.append(command.arguments)
        return ShortRun(
            ending: .exited(code: 0), output: plan, outputCut: false, errorByteCount: 0)
    }

    func start(_ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int) async
        -> LongRunStart
    {
        ran.append(command.arguments)
        // The app never starts a second download. If it did, that one could
        // not start, so the test sees it counted rather than two downloads
        // waiting on the one fed run.
        guard !startedOne else { return .couldNotStart }
        startedOne = true
        return .started(download)
    }
}

@MainActor private final class DownloadRig {
    let tree = MadeUpTree(userNumber: 501, home: home, temporary: "/private/tmp/made-up")
    let commands: PlanThenDownload
    let navigation = Navigation(top: .setUp(.model))
    let acts = ActRig(capabilities: ["link"])
    lazy var flow = SetUpFlow(
        steps: StepRunner(
            commandPath: commandPath, checkoutFolder: checkout, commands: commands, files: tree,
            log: LogList(), notSetUp: { true }),
        acts: acts.runner, loader: acts.link.loader, navigation: navigation,
        notSetUp: { true }, thisMacsZone: { "Europe/London" }, setUpDone: {})
    var model: ModelDownload { flow.model }

    init(plan: [UInt8] = madeUpPlan) {
        commands = PlanThenDownload(plan: plan)
        for folder in [checkout, checkout + "/.venv", checkout + "/.venv/bin"] {
            tree.add(
                PathFacts(
                    path: folder, kind: .folder, ownerNumber: 501, permissions: 0o755,
                    accessListAllowsWriting: false))
        }
        tree.add(
            PathFacts(
                path: commandPath, kind: .file, ownerNumber: 501, permissions: 0o755,
                accessListAllowsWriting: false))
    }

    /// Waits until the app reads the download's next line.
    func downloadWaits() async {
        while await !commands.download.waiting, !Task.isCancelled {
            await Task.yield()
        }
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func thePlanIsReadOnceAndNamesWhatWouldCome() async {
    let rig = DownloadRig()
    await rig.model.readPlan()
    await rig.model.readPlan()
    #expect(rig.model.plan?.name == "made-up-model")
    #expect(rig.model.plan?.sizeBytes == 200)
    #expect(rig.model.plan?.source == "made-up/model")
    #expect(await rig.commands.ran == [["models", "fetch", "--plan"]])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPlanMissingAFieldDownloadsNothing() async {
    let rig = DownloadRig(plan: Array(#"{"ok": true, "name": "made-up-model"}"#.utf8))
    await rig.model.readPlan()
    #expect(rig.model.plan == nil)
    guard case .failed(let failure) = rig.model.failure else {
        Issue.record("The plan's failure was not kept")
        return
    }
    #expect(failure.reason == StepReason.badOutput)
    let downloaded = await rig.model.download()
    #expect(!downloaded)
    #expect(await rig.commands.ran.count == 1)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theDownloadTakesThePlansNameAndShowsHowMuchCame()
    async
{
    let rig = DownloadRig()
    await rig.model.readPlan()
    async let downloaded: Void = rig.flow.downloadModel()
    await rig.downloadWaits()
    #expect(rig.model.part == 0)
    // The second file's line: 50 of its 100 bytes, 150 of the whole 200.
    await rig.commands.download.give(
        #"{"progress": {"file": "two.gguf", "done_bytes": 50, "of_bytes": 100, "#
            + #""all_done_bytes": 150, "all_bytes": 200}}"#)
    await rig.downloadWaits()
    #expect(rig.model.part == 0.75)
    #expect(rig.navigation.current == .setUp(.model))
    await rig.commands.download.give(#"{"ok": true}"#)
    await rig.commands.download.give(.ended(.exited(code: 0), errorByteCount: 0))
    await downloaded
    #expect(await rig.commands.ran.last == ["models", "fetch", "made-up-model"])
    #expect(rig.model.part == nil)
    #expect(rig.flow.downloaded)
    #expect(rig.navigation.current == .setUp(.updates))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStoppedDownloadStaysWithNoFailure() async {
    let rig = DownloadRig()
    await rig.model.readPlan()
    async let downloaded: Void = rig.flow.downloadModel()
    await rig.downloadWaits()
    await rig.model.stop()
    await downloaded
    #expect(rig.model.failure == nil)
    #expect(rig.model.part == nil)
    #expect(!rig.flow.downloaded)
    #expect(rig.navigation.current == .setUp(.model))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFailedDownloadStaysAndSaysSo() async {
    let rig = DownloadRig()
    await rig.model.readPlan()
    async let downloaded: Void = rig.flow.downloadModel()
    await rig.downloadWaits()
    await rig.commands.download.give(
        #"{"ok": false, "reason": "made_up_reason", "message": "made-up words"}"#)
    await rig.commands.download.give(.ended(.exited(code: 1), errorByteCount: 0))
    await downloaded
    guard case .failed(let failure) = rig.model.failure else {
        Issue.record("The download's failure was not kept")
        return
    }
    #expect(failure.reason == "made_up_reason")
    #expect(!rig.flow.downloaded)
    #expect(rig.navigation.current == .setUp(.model))
}

@MainActor @Test(.timeLimit(.minutes(1))) func nothingDownloadsBeforeThePlanIsRead() async {
    let rig = DownloadRig()
    let downloaded = await rig.model.download()
    #expect(!downloaded)
    #expect(await rig.commands.ran.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSecondPressWhileTheDownloadStartsStartsNothing()
    async
{
    let rig = DownloadRig()
    await rig.model.readPlan()
    async let first = rig.model.download()
    async let second = rig.model.download()
    await rig.downloadWaits()
    await rig.commands.download.give(#"{"ok": true}"#)
    await rig.commands.download.give(.ended(.exited(code: 0), errorByteCount: 0))
    let ended = await [first, second]
    #expect(ended.filter { $0 }.count == 1)
    let downloads = await rig.commands.ran.filter { $0 == ["models", "fetch", "made-up-model"] }
    #expect(downloads.count == 1)
}
