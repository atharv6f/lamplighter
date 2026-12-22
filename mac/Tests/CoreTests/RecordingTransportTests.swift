// The trial app's recording transport: every byte passes through as it was,
// and each whole line, from either end, is written into the file in the
// format the replay transport plays, however the bytes were cut.

import Foundation
import Ports
import TestKit
import Testing

@Test(.timeLimit(.minutes(1))) func everyWholeLineIsRecordedFromTheEndItCameFrom() async throws {
    let path = FileManager.default.temporaryDirectory
        .appendingPathComponent("recording-\(UUID().uuidString).jsonl").path
    defer { try? FileManager.default.removeItem(atPath: path) }
    let pipe = PipeTransport(listeningOn: ["/made-up/trial.sock"])
    let recording = RecordingTransport(wrapping: pipe, path: path)

    guard case .opened(let connection) = await recording.open(path: "/made-up/trial.sock") else {
        Issue.record("The recorded transport did not open")
        return
    }
    let farEnd = await pipe.nextFarEnd()
    // A line cut in two on the way, and two lines in one piece.
    #expect(await connection.send(Array(#"{"method": "link."#.utf8)) == .sent)
    #expect(await connection.send(Array("hello\"}\n".utf8)) == .sent)
    await farEnd.write(Array("{\"result\": 1}\n{\"result\": 2}\n".utf8))
    #expect(await farEnd.readLine() == Array(#"{"method": "link.hello"}"#.utf8))
    #expect(await connection.receive() == .bytes(Array("{\"result\": 1}\n{\"result\": 2}\n".utf8)))
    // A line not yet finished is not written.
    await farEnd.write(Array(#"{"half": "#.utf8))
    _ = await connection.receive()

    let text = try String(contentsOfFile: path, encoding: .utf8)
    #expect(
        text.split(separator: "\n") == [
            #"{"from": "client", "line": {"method": "link.hello"}}"#,
            #"{"from": "service", "line": {"result": 1}}"#,
            #"{"from": "service", "line": {"result": 2}}"#,
        ])
}

@Test func aSocketThatDoesNotOpenIsNotRecorded() async {
    let path = FileManager.default.temporaryDirectory
        .appendingPathComponent("recording-\(UUID().uuidString).jsonl").path
    defer { try? FileManager.default.removeItem(atPath: path) }
    let recording = RecordingTransport(
        wrapping: PipeTransport(listeningOn: []), path: path)
    guard case .notOpened = await recording.open(path: "/made-up/none.sock") else {
        Issue.record("A socket nobody listens on opened")
        return
    }
    #expect((try? String(contentsOfFile: path, encoding: .utf8)) == "")
}

@Test func onlyTheRecordArgumentRecordsTheTrialCopy() {
    #expect(
        recordingFile(["/made-up/Trial", "--record", "/made-up/r.jsonl"]) == "/made-up/r.jsonl")
    #expect(recordingFile(["/made-up/Trial", "--record"]) == nil)
    let path = FileManager.default.temporaryDirectory
        .appendingPathComponent("recording-\(UUID().uuidString).jsonl").path
    defer { try? FileManager.default.removeItem(atPath: path) }
    let socket = PipeTransport(listeningOn: [])
    #expect(trialCopyTransport(["/made-up/Trial"], socket: socket) is PipeTransport)
    #expect(
        trialCopyTransport(["/made-up/Trial", "--record", path], socket: socket)
            is RecordingTransport)
}

@Test func onlyTheBookArgumentGivesEachDrawingOfAFixtureItsOwnFile() throws {
    let drawing = try #require(UUID(uuidString: "00000000-0000-0000-0000-00000000000A"))
    #expect(
        requestBookFile(
            ["/made-up/Trial", "--book", "/made-up/book"], fixturePath: "/made-up/F/main.json",
            drawing: drawing)
            == "/made-up/book/main-00000000-0000-0000-0000-00000000000A.jsonl")
    #expect(requestBookFolder(["/made-up/Trial", "--book"]) == nil)
    #expect(
        requestBookFile(
            ["/made-up/Trial", "--record", "/made-up/r.jsonl"], fixturePath: "/made-up/main.json",
            drawing: drawing) == nil)
}
