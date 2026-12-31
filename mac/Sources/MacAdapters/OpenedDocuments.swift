// The copies of documents that Word and Pages open, each in a folder of its own
// in the app's support folder, and the way they are read back.

import AppKit
import CryptoKit
import Foundation
import Ports

/// Keeps each copy as a file, and opens it through macOS's workspace.
public struct OpenedDocuments: DocumentApps {
    private static let kept: TimeInterval = 30 * 24 * 3600
    /// The first time, macOS asks the owner, who may take a while to answer.
    private static let askSeconds = 120.0
    private static let plain = /[A-Za-z0-9-]{1,100}/

    private let folder: URL
    /// Lamplighter's small app that asks Pages, inside this one.
    private let helper: String
    private let commands: any CommandRunner

    /// Keeps the copies in this folder. `helper` is the path of the small app
    /// that may ask Pages, which `commands` opens.
    public init(folder: URL, helper: String, commands: any CommandRunner) {
        self.folder = folder
        self.helper = helper
        self.commands = commands
    }

    /// The copies of the app that runs now.
    public static func ofThisApp(commands: any CommandRunner) -> OpenedDocuments {
        let support = FileManager.default.urls(
            for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return OpenedDocuments(
            folder: support.appending(path: "Lamplighter/Opened", directoryHint: .isDirectory),
            helper: Bundle.main.bundleURL.appending(
                path: "Contents/Helpers/Lamplighter Pages.app"
            ).path,
            commands: commands)
    }

    /// Gives the apps that macOS knows of.
    public func installed() async -> [DocumentApp] {
        DocumentApp.allCases.filter { Self.place(of: $0) != nil }
    }

    /// Writes the copy into its new folder, with no rights for anyone else.
    public func put(_ data: Data, as copy: OpenedCopy) async -> Bool {
        letGoOfOld()
        guard let file = file(of: copy) else { return false }
        do {
            try FileManager.default.createDirectory(
                at: file.deletingLastPathComponent(), withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700])
            try data.write(to: file, options: .withoutOverwriting)
            return true
        } catch {
            return false
        }
    }

    /// Opens the file the way Finder does, which also lets the app read it.
    public func open(_ copy: OpenedCopy, in app: DocumentApp) async -> Opening {
        guard let file = file(of: copy), FileManager.default.fileExists(atPath: file.path),
            let place = Self.place(of: app)
        else { return .notOpened }
        do {
            _ = try await NSWorkspace.shared.open(
                [file], withApplicationAt: place, configuration: NSWorkspace.OpenConfiguration())
            return .opened
        } catch {
            return .notOpened
        }
    }

    /// Reads Word's file, or asks Pages for a new one.
    public func now(_ copy: OpenedCopy, in app: DocumentApp) async -> CopyAsked {
        guard let file = file(of: copy) else { return .failed }
        return app == .word ? read(file) : await askPages(for: file)
    }

    private func askPages(for file: URL) async -> CopyAsked {
        let folder = file.deletingLastPathComponent().appending(
            path: "asked-" + UUID().uuidString, directoryHint: .isDirectory)
        let request = folder.appending(path: "request"), answer = folder.appending(path: "answer")
        let made = folder.appending(path: "made.docx")
        let files = FileManager.default
        defer { try? files.removeItem(at: folder) }
        do {
            try files.createDirectory(
                at: folder, withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700])
            let name = file.deletingPathExtension().lastPathComponent
            try JSONEncoder().encode(["name": name, "to": made.path]).write(to: request)
            try Data().write(to: answer)
        } catch { return .failed }
        _ = await commands.run(
            Command(
                program: "/usr/bin/open",
                arguments: [
                    "-W", "-n", "-g", "--stdin", request.path, "--stdout", answer.path, helper,
                ],
                folder: folder.path, environment: [:]),
            input: [], timeLimit: Self.askSeconds, outputCap: 1000)
        return
            switch files.contents(atPath: answer.path).map({ String(decoding: $0, as: UTF8.self) })
        {
        case "made": read(made)
        case "not open": .notOpen
        case "several": .severalOpen
        case "not allowed": .notAllowed
        default: .failed
        }
    }

    private func read(_ file: URL) -> CopyAsked {
        guard let data = FileManager.default.contents(atPath: file.path) else { return .failed }
        let hash = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        return .file(CopyBytes(data: data, sha256: hash))
    }

    private func file(of copy: OpenedCopy) -> URL? {
        guard copy.id.wholeMatch(of: Self.plain) != nil else { return nil }
        let own = folder.appending(path: copy.id, directoryHint: .isDirectory)
        let file = own.appending(path: copy.name, directoryHint: .notDirectory)
        // A name with a slash or two dots would lead somewhere else.
        guard file.deletingLastPathComponent().standardizedFileURL == own.standardizedFileURL,
            file.standardizedFileURL.path != own.standardizedFileURL.path
        else { return nil }
        return file
    }

    private static func place(of app: DocumentApp) -> URL? {
        let name =
            switch app {
            case .word: "com.microsoft.Word"
            case .pages: "com.apple.iWork.Pages"
            }
        return NSWorkspace.shared.urlForApplication(withBundleIdentifier: name)
    }

    private func letGoOfOld() {
        let files = FileManager.default
        let copies =
            (try? files.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []
        for own in copies {
            let inside =
                (try? files.contentsOfDirectory(
                    at: own, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
            let changed = inside.compactMap {
                try? $0.resourceValues(forKeys: [.contentModificationDateKey])
                    .contentModificationDate
            }
            if let newest = changed.max(), newest.timeIntervalSinceNow < -Self.kept {
                try? files.removeItem(at: own)
            }
        }
    }
}
