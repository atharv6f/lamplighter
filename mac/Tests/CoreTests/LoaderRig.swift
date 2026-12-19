// A link client and a read loader on a pipe, with a service the test plays
// line by line, and the lines such a service writes.

import Core
import Foundation
import LinkRecords
import TestKit

let loaderSocket = "/made-up/service.sock"

func encodedJSON(_ value: some Encodable) -> String {
    String(decoding: (try? JSONEncoder().encode(value)) ?? Data(), as: UTF8.self)
}

func resultLine(_ id: Int, _ result: some Encodable) -> [UInt8] {
    Array(#"{"jsonrpc":"2.0","id":\#(id),"result":\#(encodedJSON(result))}"#.utf8) + [10]
}

func refusalLine(_ id: Int, kind: String, reason: String, retryAfterMs: Int? = nil)
    -> [UInt8]
{
    let wait = retryAfterMs.map { #","retry_after_ms":\#($0)"# } ?? ""
    return Array(
        #"{"jsonrpc":"2.0","id":\#(id),"error":{"code":-32000,"message":"m","data":{"kind":"\#(kind)","effect":"none","reason":"\#(reason)","message":{"text":"made-up","source":"harness","unseen":[],"cut":false}\#(wait)}}}"#
            .utf8) + [10]
}

/// A line the client sent, read as an object.
func sentCall(_ farEnd: PipeFarEnd) async -> [String: Json] {
    guard let line = await farEnd.readLine(),
        let object = try? JSONDecoder().decode([String: Json].self, from: Data(line))
    else { return [:] }
    return object
}

func callNumber(_ line: [String: Json]) -> Int {
    if case .int(let id) = line["id"] { return id }
    return -1
}

@MainActor final class LoaderRig {
    let store = Store()
    let transport = PipeTransport(listeningOn: [loaderSocket])
    let linkClock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    /// The loader's own clock, so its waits are counted apart from the
    /// client's, on a Mac whose zone is not UTC.
    let loaderClock = HandClock(
        startingAt: Date(timeIntervalSince1970: 1_796_854_504), zone: "America/Los_Angeles")
    let client: LinkClient
    let loader: ReadLoader

    /// The capabilities the service lists.
    let capabilities: [String]
    /// Whether the store was caught up when the base reads were in, noted
    /// before the test's service closes the connection.
    var caughtUpOnceRead = false

    init(
        capabilities: [String] = [
            "link", "sessions", "run_record", "notices", "experiments", "skills", "jobs",
        ]
    ) {
        self.capabilities = capabilities
        client = LinkClient(
            store: store, transport: transport, clock: linkClock, log: LogList(),
            role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
        loader = ReadLoader(client: client, store: store, clock: loaderClock)
    }

    /// Connects, answering the hello and, when the service lists `watch`,
    /// opening the stream from an empty snapshot, and gives the far end.
    func connect() async -> PipeFarEnd {
        async let connecting = client.connect(path: loaderSocket)
        let farEnd = await transport.nextFarEnd()
        let hello = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(hello),
                LinkHelloReturns(
                    protocol: 1, minor: 0, role: LinkRole(rawValue: "service"),
                    capabilities: capabilities,
                    limits: LinkLimits(frameBytes: 1_048_576, page: 200, textChars: 16_000),
                    owner: OwnerFacts(phonePaired: false), proofs: [], codeRevision: "made-up")))
        if capabilities.contains("watch") {
            let open = await sentCall(farEnd)
            await farEnd.write(resultLine(callNumber(open), MadeUp.snapshot(head: 1)))
        }
        _ = await connecting
        return farEnd
    }

    /// Waits until the loader is waiting on its clock.
    func loaderWaits() async {
        // A time limit cancels the test, and a loop that never asks would
        // hold it for ever.
        while loaderClock.waitCount == 0, !Task.isCancelled {
            await Task.yield()
        }
    }

    /// Makes a read and says whether the next line the client sends is that
    /// read, so no line was sent before it.
    func nextIsOnlyARead(_ farEnd: PipeFarEnd) async -> Bool {
        let params = SessionGetParams(session: SessionId(rawValue: "x"))
        async let read = client.read(Calls.sessionGet, params) { _ in }
        let call = await sentCall(farEnd)
        await farEnd.write(
            resultLine(
                callNumber(call), SessionGetReturns(session: MadeUp.session("x"), atPos: 1)))
        _ = await read
        return call["method"] == .string("session.get")
    }
}
