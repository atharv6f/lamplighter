// A source: the base reads on its first link and every held read again on
// the next, the keys read on the main source only, a status that lets the
// reads waiting for the service go again, and two sources' stores apart.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

private func hello(_ capabilities: [String], role: LinkRole) -> LinkHelloReturns {
    LinkHelloReturns(
        protocol: 1, minor: 0, role: role, capabilities: capabilities,
        limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
        owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")
}

private func message(_ method: String, _ params: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","method":"\#(method)","params":\#(encodedJSON(params))}"#.utf8)
        + [10]
}

private let statusAnswer = StatusGetReturns(status: MadeUp.status("serving"), revs: [:], atPos: 1)

/// A source on a pipe, with a service the test plays.
@MainActor private final class SourceRig {
    let socket: String
    let transport: PipeTransport
    let source: Source
    let capabilities: [String]

    init(_ role: LinkRole, capabilities: [String], socket: String = "/made-up/service.sock") {
        self.socket = socket
        self.capabilities = capabilities
        transport = PipeTransport(listeningOn: [socket])
        source = Source(
            role: role, transport: transport,
            clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)),
            log: LogList(), appVersion: "0.0.1")
    }

    /// Connects, answering the hello and, when `watch` is listed, opening the
    /// stream from an empty snapshot.
    func connect() async -> PipeFarEnd {
        async let connecting = source.client.connect(path: socket)
        let farEnd = await transport.nextFarEnd()
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(callNumber(call), hello(capabilities, role: source.role)))
        if capabilities.contains("watch") {
            let open = await sentCall(farEnd)
            await farEnd.write(resultLine(callNumber(open), MadeUp.snapshot(head: 1)))
        }
        _ = await connecting
        return farEnd
    }

    /// Answers each read the source sends while it links, and gives their
    /// names in the order they came.
    func link(_ farEnd: PipeFarEnd, answering count: Int) async -> [String] {
        async let linked: Void = source.linked()
        var names: [String] = []
        for _ in 0..<count {
            let call = await sentCall(farEnd)
            guard case .string(let name) = call["method"] else { break }
            names.append(name)
            await farEnd.write(resultLine(callNumber(call), answer(to: name)))
        }
        await linked
        return names
    }

    /// Says whether the next line the source sends is a read the test makes,
    /// so no other line was sent before it.
    func sendsNothingElse(_ farEnd: PipeFarEnd) async -> Bool {
        async let read = source.client.read(Calls.statusGet, StatusGetParams()) { _ in }
        let call = await sentCall(farEnd)
        await farEnd.write(resultLine(callNumber(call), statusAnswer))
        _ = await read
        return call["method"] == .string("status.get")
    }
}

private func answer(to read: String) -> any Encodable {
    switch read {
    case "folder.list": FolderListReturns(folders: [], rev: Rev(rawValue: "r1"), atPos: 1)
    case "key.list": KeyListReturns(keys: [], anchors: [], proofs: [], atPos: 1)
    default: statusAnswer
    }
}

@MainActor @Test(.timeLimit(.minutes(1)))
func aReadAskedBeforeTheFirstLinkIsSentOnceThereIsOne() async {
    let rig = SourceRig(.service, capabilities: ["link"])
    let loader = rig.source.loader
    // A screen that is open while the service is still starting.
    await loader.open(Calls.folderList, FolderListParams())
    #expect(loader.state(Calls.folderList, FolderListParams()) == .failed(.notLinked))
    let farEnd = await rig.connect()
    #expect(Set(await rig.link(farEnd, answering: 2)) == ["status.get", "folder.list"])
    #expect(loader.state(Calls.folderList, FolderListParams()).answer != nil)
}

@MainActor @Test(.timeLimit(.minutes(1)))
func theFirstLinkOpensTheBaseReadsAndTheNextSendsThemAgain()
    async
{
    let rig = SourceRig(.service, capabilities: ["link", "folders"])
    let first = await rig.connect()
    // With no stream, the status is read first.
    #expect(await rig.link(first, answering: 2) == ["status.get", "folder.list"])
    #expect(rig.source.store.caughtUp)
    await rig.source.client.close()
    let second = await rig.connect()
    let again = await rig.link(second, answering: 2)
    #expect(Set(again) == ["status.get", "folder.list"])
    #expect(await rig.sendsNothingElse(second))
    // Held once each, so one close lets each go.
    #expect(rig.source.loader.entries.values.map(\.screens) == [1, 1])
    // A drop leaves what was held to be drawn, but not as current.
    await rig.source.client.close()
    #expect(!rig.source.store.caughtUp)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyTheMainSourceReadsTheEnrolledKeys() async {
    let capabilities = ["link", "signed_confirmation"]
    let main = SourceRig(.service, capabilities: capabilities)
    let mainEnd = await main.connect()
    #expect(await main.link(mainEnd, answering: 2) == ["status.get", "key.list"])
    let trial = SourceRig(.trial, capabilities: capabilities)
    let trialEnd = await trial.connect()
    #expect(await trial.link(trialEnd, answering: 1) == ["status.get"])
    #expect(await trial.sendsNothingElse(trialEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aStatusSignalSendsAgainWhatWaitedForTheService()
    async
{
    let rig = SourceRig(.service, capabilities: ["link", "watch", "run_record"])
    let farEnd = await rig.connect()
    let run = RunChangesParams(run: RunId(rawValue: "r1"))
    async let opened: Void = rig.source.loader.open(Calls.runChanges, run)
    let call = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(call), kind: "unavailable", reason: "not_ready"))
    await opened
    await farEnd.write(
        message(
            "watch.signal",
            WatchSignalParams(signal: .status(StatusSignal(status: MadeUp.status("serving"))))))
    let again = await sentCall(farEnd)
    #expect(again["method"] == .string("run.changes"))
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatOneSourceReadsStaysInItsOwnStore() async {
    let capabilities = ["link", "watch"]
    let main = SourceRig(.service, capabilities: capabilities)
    let trial = SourceRig(.trial, capabilities: capabilities, socket: "/made-up/trial.sock")
    _ = await main.connect()
    let trialEnd = await trial.connect()
    await trialEnd.write(
        message(
            "watch.changes",
            WatchChangesParams(
                pos: 2, at: Time(Date(timeIntervalSince1970: 1_796_854_504)),
                changes: [.session(SessionChange(session: MadeUp.session("s1")))])))
    #expect(await trial.sendsNothingElse(trialEnd))
    #expect(trial.source.store.sessions[SessionId(rawValue: "s1")] != nil)
    #expect(main.source.store.sessions.isEmpty)
}
