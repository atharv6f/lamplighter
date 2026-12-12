// The two sides of the owner link together: the app's socket adapter and link
// client against the service's Python fake, served on a real socket by the
// service's own socket server. It names the calls it checks and asserts on
// those alone, so a call the fake learns later cannot turn it red.

import Core
import Foundation
import LinkRecords
import MacAdapters
import Ports
import TestKit
import Testing

/// The repository's root, which holds the Python project.
private let repositoryRoot = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent()

@MainActor @Test(.timeLimit(.minutes(2))) func theAppLinksToTheFakeAndReadsItsStatus() async throws
{
    try await withServedFake(role: "service") { path in
        let store = Store()
        let log = LogList()
        let client = LinkClient(
            store: store, transport: SocketTransport(), clock: SystemClock(), log: log,
            role: LinkRole(rawValue: "service"), appVersion: "0.0.1")
        let connecting = await client.connect(path: path)
        #expect(connecting == .linked, "The log: \(log.events)")
        #expect(store.facts?.offers("link") == true)
        let answer = await client.read(Calls.statusGet, StatusGetParams()) { store.applyRead($0) }
        guard case .answered(let status) = answer else {
            Issue.record("status.get was not answered: \(answer). The log: \(log.events)")
            return
        }
        #expect(store.status == status.status)
        await client.close()
    }
}

@MainActor @Test(.timeLimit(.minutes(2))) func theTrialAppLinksToTheFakeServedAsTrial() async throws
{
    try await withServedFake(role: "trial") { path in
        let log = LogList()
        let client = LinkClient(
            store: Store(), transport: SocketTransport(), clock: SystemClock(), log: log,
            role: LinkRole(rawValue: "trial"), appVersion: "0.0.1")
        #expect(await client.connect(path: path) == .linked, "The log: \(log.events)")
        await client.close()
    }
}

/// Serves the Python fake as the role given on a socket of its own, runs the
/// body with the socket's path once it takes connections, then stops the fake
/// whatever the body found.
@MainActor private func withServedFake(
    role: String, _ body: @MainActor (String) async -> Void
) async throws {
    // A Unix socket's path has room for 104 bytes on macOS, and the user's
    // temporary folder there is long, so the socket goes straight in /tmp.
    let path = "/tmp/lamplighter-two-sided-\(UUID().uuidString.prefix(8)).sock"
    let fake = Process()
    // The project's own Python, which `uv sync` set up, so the stop signal
    // reaches the fake itself and not a launcher in front of it.
    fake.executableURL = repositoryRoot.appendingPathComponent(".venv/bin/python")
    fake.arguments = ["-m", "tests.owner_link.serve_fake", path, "--role", role]
    fake.currentDirectoryURL = repositoryRoot
    let output = Pipe()
    fake.standardOutput = output
    let (exits, exited) = AsyncStream.makeStream(of: Int32.self)
    fake.terminationHandler = { ended in
        exited.yield(ended.terminationStatus)
        exited.finish()
    }
    try fake.run()
    let ready = await firstLine(of: output.fileHandleForReading)
    if ready == "Serving the fake owner link at \(path) as \(role)." {
        await body(path)
    } else {
        Issue.record("The fake did not start. It printed: \(ready ?? "nothing")")
    }
    // The fake stops on SIGTERM, closing its socket. One that ended early
    // has its own status, which is not 0.
    if fake.isRunning {
        fake.terminate()
    }
    var status: Int32?
    for await code in exits {
        status = code
    }
    #expect(status == 0)
}

/// The first line the fake prints, or nil if its output ends first.
private func firstLine(of output: FileHandle) async -> String? {
    await withCheckedContinuation { continuation in
        // Reading blocks until the fake prints, so it runs off the test's actor.
        DispatchQueue.global().async {
            var bytes = Data()
            while true {
                let chunk = output.availableData
                if chunk.isEmpty {
                    continuation.resume(returning: nil)
                    return
                }
                bytes.append(chunk)
                if let end = bytes.firstIndex(of: UInt8(ascii: "\n")) {
                    continuation.resume(returning: String(decoding: bytes[..<end], as: UTF8.self))
                    return
                }
            }
        }
    }
}
