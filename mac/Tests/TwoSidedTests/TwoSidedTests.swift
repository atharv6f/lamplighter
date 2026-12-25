// The two sides of the owner link together: the app's socket adapter and link
// client against the service's Python fake, and against the whole service as
// its own tests build it, each served on a real socket by the service's own
// socket server. It names the calls it checks and asserts on those alone, so a
// call the service learns later cannot turn it red.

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

@MainActor @Test(.timeLimit(.minutes(2)), arguments: Served.allCases)
func theAppLinksAndReadsTheStatus(served: Served) async throws {
    try await withServed(served, role: "service") { path in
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

@MainActor @Test(.timeLimit(.minutes(2)), arguments: Served.allCases)
func theTrialAppLinksToTheTrial(served: Served) async throws {
    try await withServed(served, role: "trial") { path in
        let log = LogList()
        let client = LinkClient(
            store: Store(), transport: SocketTransport(), clock: SystemClock(), log: log,
            role: LinkRole(rawValue: "trial"), appVersion: "0.0.1")
        #expect(await client.connect(path: path) == .linked, "The log: \(log.events)")
        await client.close()
    }
}

@MainActor @Test(.timeLimit(.minutes(2)))
func aTextFileAddedComesBackWithItsOwnBytes() async throws {
    try await withServed(.service, role: "service") { path in
        let log = LogList()
        let source = Source(
            role: LinkRole(rawValue: "service"), transport: SocketTransport(),
            clock: SystemClock(), log: log, appVersion: "0.0.1")
        #expect(await source.client.connect(path: path) == .linked, "The log: \(log.events)")
        let acts = ActRunner(
            client: source.client, ids: SystemIds(), clock: SystemClock(), log: log,
            presence: ScriptedPresence(), signer: KeysInMemory(), maySend: { _ in true })
        // A line's end of two characters, and more than one piece of text.
        let table = Data(String(repeating: "green tea,12\r\n", count: 3_000).utf8)
        let added = acts.attachments()
        await added.add([PickedFile(name: "tins.csv", kind: .file, data: table)])
        if let file = added.all.first?.file {
            #expect(file.fileKind == .text)
            #expect(await source.imageFiles.data(of: file) == table)
        } else {
            Issue.record("The file was not added: \(added.all). The log: \(log.events)")
        }
        await source.client.close()
    }
}

/// What answers the app: the Python fake, which keeps the link's gates and
/// shapes, or the whole service, which keeps its rules too.
enum Served: String, CaseIterable, Sendable {
    case fake
    case service

    /// The Python module that serves it, and its arguments: the fake takes
    /// a socket's path, and the service a folder it makes its store in.
    func arguments(place: String, role: String) -> [String] {
        switch self {
        case .fake: ["-m", "tests.owner_link.serve_fake", "\(place).sock", "--role", role]
        case .service: ["-m", "tests.owner_link.serve_real", place, "--role", role]
        }
    }

    /// The socket's path, read from the line it prints once the socket takes
    /// connections, or nil if the line is not that one.
    func socket(place: String, role: String, ready: String) -> String? {
        switch self {
        case .fake:
            ready == "Serving the fake owner link at \(place).sock as \(role)."
                ? "\(place).sock" : nil
        case .service:
            ready.hasPrefix("Serving the real service at ") && ready.hasSuffix(".")
                ? String(ready.dropFirst("Serving the real service at ".count).dropLast())
                : nil
        }
    }
}

/// Serves the fake or the service as the role given on a socket of its own,
/// runs the body with the socket's path once it takes connections, then stops
/// what was served whatever the body found.
@MainActor private func withServed(
    _ served: Served, role: String, _ body: @MainActor (String) async -> Void
) async throws {
    // A Unix socket's path has room for 104 bytes on macOS, and the user's
    // temporary folder there is long, so the socket, or the service's folder
    // that holds it, goes straight in /tmp.
    let place = "/tmp/lamplighter-two-sided-\(UUID().uuidString.prefix(8))"
    let program = Process()
    // The project's own Python, which `uv sync` set up, so the stop signal
    // reaches the program itself and not a launcher in front of it.
    program.executableURL = repositoryRoot.appendingPathComponent(".venv/bin/python")
    program.arguments = served.arguments(place: place, role: role)
    program.currentDirectoryURL = repositoryRoot
    let output = Pipe()
    program.standardOutput = output
    let (exits, exited) = AsyncStream.makeStream(of: Int32.self)
    program.terminationHandler = { ended in
        exited.yield(ended.terminationStatus)
        exited.finish()
    }
    try program.run()
    let ready = await firstLine(of: output.fileHandleForReading)
    if let ready, let path = served.socket(place: place, role: role, ready: ready) {
        await body(path)
    } else {
        Issue.record("The \(served) did not start. It printed: \(ready ?? "nothing")")
    }
    // Both stop on SIGTERM, closing the socket. One that ended early has its
    // own status, which is not 0.
    if program.isRunning {
        program.terminate()
    }
    var status: Int32?
    for await code in exits {
        status = code
    }
    #expect(status == 0)
    // The service's store, and the folders its tools work in.
    try? FileManager.default.removeItem(atPath: place)
}

/// The first line printed, or nil if the output ends first.
private func firstLine(of output: FileHandle) async -> String? {
    await withCheckedContinuation { continuation in
        // Reading blocks until a line is printed, so it runs off the test's actor.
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
