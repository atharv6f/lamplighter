// The copies an installed app makes of itself: into the Applications folder, and
// the version it keeps to go back to. Each is checked before it is used. The
// apps here are made up and signed for this Mac alone.

import Foundation
import Ports
import Testing

@testable import MacAdapters

/// A folder with a made-up app in it, signed as it stands.
private final class AppFolder: Sendable {
    let folder = FileManager.default.temporaryDirectory.appending(path: "app-copies-\(UUID())")
    var app: URL { folder.appending(path: "Downloads/Lamplighter.app") }
    var applications: URL { folder.appending(path: "Applications") }
    var placed: URL { applications.appending(path: "Lamplighter.app") }
    var state: URL { folder.appending(path: "State") }

    init(number: Int = 14) throws {
        for made in [applications, state] {
            try FileManager.default.createDirectory(at: made, withIntermediateDirectories: true)
        }
        try makeApp(at: app, number: number)
    }

    deinit { try? FileManager.default.removeItem(at: folder) }

    func makeApp(at place: URL, number: Int, id: String = "test.made-up.lamplighter") throws {
        let contents = place.appending(path: "Contents")
        for inner in ["MacOS", "Resources"] {
            try FileManager.default.createDirectory(
                at: contents.appending(path: inner), withIntermediateDirectories: true)
        }
        try FileManager.default.copyItem(
            at: URL(fileURLWithPath: "/usr/bin/true"),
            to: contents.appending(path: "MacOS/Lamplighter"))
        let info: [String: Any] = [
            "CFBundleExecutable": "Lamplighter", "CFBundlePackageType": "APPL",
            "CFBundleIdentifier": id, "CFBundleVersion": "\(number)",
        ]
        try PropertyListSerialization.data(fromPropertyList: info, format: .xml, options: 0)
            .write(to: contents.appending(path: "Info.plist"))
        try Data("part".utf8).write(to: part(of: place))
        try run("/usr/bin/codesign", "--force", "--sign", "-", place.path)
    }

    /// A file the signature holds.
    func part(of app: URL) -> URL { app.appending(path: "Contents/Resources/part.txt") }

    func has(_ place: URL) -> Bool { FileManager.default.fileExists(atPath: place.path) }
}

private func run(_ program: String, _ words: String...) throws {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: program)
    process.arguments = words
    process.standardError = FileHandle.nullDevice
    try process.run()
    process.waitUntilExit()
    #expect(process.terminationStatus == 0, "\(program)")
}

/// What was opened, in order.
private actor Opened {
    var places: [URL] = []
    func open(_ place: URL) -> Bool {
        places.append(place)
        return true
    }
}

private func place(_ made: AppFolder, folders: [URL]? = nil, _ opened: Opened) -> AppPlaceOnDisk {
    AppPlaceOnDisk(
        app: made.app, folders: folders ?? [made.applications], endTheOthers: {},
        open: { await opened.open($0) })
}

private func kept(_ made: AppFolder, _ opened: Opened) -> KeptVersionOnDisk {
    KeptVersionOnDisk(
        folder: made.state, app: made.app, number: 14, open: { _ = await opened.open($0) })
}

@Test func anAppIsInApplicationsOnlyUnderOneOfThem() throws {
    let made = try AppFolder()
    #expect(!place(made, Opened()).isInApplications())
    let inside = made.folder.appending(path: "Downloads")
    #expect(place(made, folders: [made.applications, inside], Opened()).isInApplications())
    // A folder whose name only begins the same is another one.
    #expect(
        !place(made, folders: [made.folder.appending(path: "Down")], Opened()).isInApplications())
}

@Test func theAppMovesWithNoDownloadMarkAndOpensThere() async throws {
    let made = try AppFolder()
    try run("/usr/bin/xattr", "-w", "-r", "com.apple.quarantine", "0081;0;Made Up;", made.app.path)
    let opened = Opened()
    #expect(await place(made, opened).moveToApplications())
    #expect(await opened.places.map(\.path) == [made.placed.path])
    #expect(await hasSigner(of: made.app, made.placed))
    for file in [made.placed, made.part(of: made.placed)] {
        #expect(getxattr(file.path, "com.apple.quarantine", nil, 0, 0, 0) == -1)
    }
}

@Test func aLamplighterInTheWayIsReplacedEvenByAnOlderOneItDidNotSign() async throws {
    let made = try AppFolder()
    try made.makeApp(at: made.placed, number: 99)
    #expect(await place(made, Opened()).moveToApplications())
    #expect(versionNumber(of: made.placed) == 14)
}

@Test func someOtherAppOfThatNameIsLeftAlone() async throws {
    let made = try AppFolder()
    try made.makeApp(at: made.placed, number: 2, id: "test.somebody-elses.app")
    let opened = Opened()
    #expect(await !place(made, opened).moveToApplications())
    #expect(versionNumber(of: made.placed) == 2)
    #expect(await opened.places.isEmpty)
}

@Test func anAppThatIsNotWholeIsNotMoved() async throws {
    let made = try AppFolder()
    try Data("changed".utf8).write(to: made.part(of: made.app))
    let opened = Opened()
    #expect(await !place(made, opened).moveToApplications())
    #expect(!made.has(made.placed))
    #expect(await opened.places.isEmpty)
}

@Test func anOwnerWhoMayNotWriteThereGetsItInTheirHomeFolder() async throws {
    let made = try AppFolder()
    let files = FileManager.default
    try files.setAttributes([.posixPermissions: 0o555], ofItemAtPath: made.applications.path)
    let own = made.folder.appending(path: "Home/Applications")
    let opened = Opened()
    #expect(await place(made, folders: [made.applications, own], opened).moveToApplications())
    #expect(await opened.places.map(\.path) == [own.path + "/Lamplighter.app"])
}

@Test func theRecordIsWhatTheServiceWrote() async throws {
    let made = try AppFolder()
    let kept = kept(made, Opened())
    #expect(await kept.record() == VersionRecord(accepted: nil, failed: nil))
    try Data("14\n".utf8).write(to: made.state.appending(path: "accepted"))
    try Data("15 2026-12-09\n".utf8).write(to: made.state.appending(path: "failed"))
    #expect(await kept.record() == VersionRecord(accepted: 14, failed: 15))
}

@Test func goingBackPutsTheKeptAppInPlaceAndOpensIt() async throws {
    let made = try AppFolder()
    let opened = Opened()
    let kept = kept(made, opened)
    await kept.keepThisApp()
    // What is in its place is not the version that was kept.
    try FileManager.default.removeItem(at: made.part(of: made.app))
    await kept.goBack(to: 14)
    #expect(made.has(made.part(of: made.app)))
    #expect(await opened.places == [made.app])
}

@Test func aKeptAppOfAnotherVersionOrNotWholeIsNotGoneBackTo() async throws {
    let made = try AppFolder()
    let opened = Opened()
    let kept = kept(made, opened)
    await kept.keepThisApp()
    await kept.goBack(to: 13)
    let copy = made.state.appending(path: "last-good-app")
    try Data("changed".utf8).write(to: made.part(of: copy))
    await kept.goBack(to: 14)
    #expect(await opened.places.isEmpty)
}

@Test func theKeptAppIsReplacedByTheOneThatRuns() async throws {
    let made = try AppFolder()
    let copy = made.state.appending(path: "last-good-app")
    try made.makeApp(at: copy, number: 13)
    await kept(made, Opened()).keepThisApp()
    #expect(versionNumber(of: copy) == 14)
}
