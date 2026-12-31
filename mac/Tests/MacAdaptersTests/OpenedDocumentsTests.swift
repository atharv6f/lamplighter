// The copies that Word and Pages open against their port's checks, in a scratch
// folder of the test's own, and how Pages is asked through the small app. A made-up
// runner plays that app, so none is ever opened.

import Foundation
import PortChecks
import Ports
import Testing

@testable import MacAdapters

private let copy = OpenedCopy(id: "k-1", name: "Harvest plan.docx")

private func scratchFolder() -> URL {
    FileManager.default.temporaryDirectory.appending(
        path: "made-up-\(UUID().uuidString)", directoryHint: .isDirectory)
}

/// Plays the small app: writes a file where it is asked to, and says this.
private actor PlayedHelper: CommandRunner {
    private let says: String
    private(set) var asked: [String: String] = [:]
    private(set) var command: Command?

    init(_ says: String) { self.says = says }

    func run(
        _ command: Command, input: [UInt8], timeLimit: Double, outputCap: Int
    ) async -> ShortRun {
        self.command = command
        let request = FileManager.default.contents(atPath: command.arguments[4]) ?? Data()
        asked = (try? JSONDecoder().decode([String: String].self, from: request)) ?? [:]
        try? Data("from Pages".utf8).write(to: URL(fileURLWithPath: asked["to"] ?? ""))
        try? Data(says.utf8).write(to: URL(fileURLWithPath: command.arguments[6]))
        return ShortRun(ending: .exited(0), output: [], outputCut: false, errorByteCount: 0)
    }

    func start(
        _ command: Command, input: [UInt8], timeLimit: Double?, lineCap: Int
    ) async -> LongRunStart { .couldNotStart }
}

private func apps(under folder: URL, _ says: String = "") -> (OpenedDocuments, PlayedHelper) {
    let helper = PlayedHelper(says)
    return (
        OpenedDocuments(folder: folder, helper: "/made-up/Helper.app", commands: helper), helper
    )
}

@Test func theMacPassesTheDocumentAppsChecks() async {
    let folder = scratchFolder()
    defer { try? FileManager.default.removeItem(at: folder) }
    await checkDocumentApps(apps(under: folder).0) {
        FileManager.default.contents(atPath: folder.appending(path: "\($0.id)/\($0.name)").path)
    }
    let own = try? FileManager.default.attributesOfItem(
        atPath: folder.appending(path: "k-1").path)
    #expect(own?[.posixPermissions] as? Int == 0o700)
}

@Test func wordsCopyIsReadFromItsFile() async {
    let folder = scratchFolder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let (apps, helper) = apps(under: folder)
    #expect(await apps.now(copy, in: .word) == .failed)
    _ = await apps.put(Data("made up".utf8), as: copy)
    // The hash is the one `shasum -a 256` gives for the same bytes.
    #expect(
        await apps.now(copy, in: .word)
            == .file(
                CopyBytes(
                    data: Data("made up".utf8),
                    sha256: "48168fa99cb7e014e77dbf4af79fc5b2a50caac8e820883ea7326f88bc713ac9")))
    #expect(await helper.command == nil)
}

@Test func pagesIsAskedThroughTheSmallApp() async throws {
    let folder = scratchFolder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let (apps, helper) = apps(under: folder, "made")
    _ = await apps.put(Data("made up".utf8), as: copy)
    guard case .file(let bytes) = await apps.now(copy, in: .pages) else {
        Issue.record("no file came")
        return
    }
    #expect(bytes.data == Data("from Pages".utf8))
    #expect(await helper.asked["name"] == "Harvest plan")
    #expect(await helper.command?.arguments.last == "/made-up/Helper.app")
    // Nothing of the asking stays beside the copy.
    #expect(
        try FileManager.default.contentsOfDirectory(
            atPath: folder.appending(path: "k-1").path) == [copy.name])
}

@Test(arguments: [
    ("not open", CopyAsked.notOpen), ("several", .severalOpen), ("not allowed", .notAllowed),
    ("failed", .failed), ("", .failed),
]) func whatTheSmallAppSaysIsWhatCame(says: String, came: CopyAsked) async {
    let folder = scratchFolder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let (apps, _) = apps(under: folder, says)
    #expect(await apps.now(copy, in: .pages) == came)
}

@Test func aCopyLeftAloneForAMonthIsRemovedAtTheNextOne() async throws {
    let folder = scratchFolder()
    defer { try? FileManager.default.removeItem(at: folder) }
    let (apps, _) = apps(under: folder)
    let fresh = OpenedCopy(id: "k-2", name: "Notes.docx")
    for each in [copy, fresh] { _ = await apps.put(Data(), as: each) }
    let old = folder.appending(path: "k-1/Harvest plan.docx").path
    try FileManager.default.setAttributes(
        [.modificationDate: Date(timeIntervalSinceNow: -31 * 24 * 3600)], ofItemAtPath: old)
    _ = await apps.put(Data(), as: OpenedCopy(id: "k-3", name: "More.docx"))
    #expect(
        try Set(FileManager.default.contentsOfDirectory(atPath: folder.path)) == ["k-2", "k-3"])
}
