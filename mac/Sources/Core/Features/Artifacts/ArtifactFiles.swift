// The files an artifact can be saved as: those the service makes, read in
// pieces, and those the app makes itself from the page.

import Foundation
import LinkRecords
import Words

/// A file made from an artifact, for the owner to put somewhere.
public struct FileToSave: Sendable, Equatable {
    /// Its name, with its ending.
    public let name: String
    /// What is in it.
    public let data: Data
}

/// One kind of file an artifact can be saved as.
public struct ArtifactFileKind {
    /// What the menu calls it.
    public let title: AppWords
    /// What the owner should know before they save it. Nil for nothing.
    public let note: AppWords?
    /// Makes it. It gives nil when it couldn't be made.
    public let make: @MainActor () async -> FileToSave?

    /// A file the app makes itself, such as a picture of the page, named
    /// after the artifact.
    public init(
        _ title: AppWords, of artifact: Artifact, ending: String,
        make: @escaping @MainActor () async -> Data?
    ) {
        self.title = title
        note = nil
        self.make = {
            guard let data = await make() else { return nil }
            // The save panel takes a slash for a colon and shows it as one.
            let name = artifact.title.replacing("/", with: " ").replacing(":", with: " ")
            return FileToSave(name: "\(name).\(ending)", data: data)
        }
    }

    /// A file the service makes from the version shown.
    init(_ title: AppWords, _ kind: ArtifactFile, of shown: ShownArtifact, loader: ReadLoader) {
        self.title = title
        note = kind == .webPage ? MadePageWords.leavesTheWalls : nil
        make = { await Self.read(kind, of: shown, loader: loader) }
    }

    /// The files the service makes from an artifact of this type.
    public static func fromService(_ shown: ShownArtifact, loader: ReadLoader) -> [Self] {
        switch shown.artifact.type {
        case .document: [Self("Word", .word, of: shown, loader: loader)]
        case .sheet:
            [
                Self("Excel", .excel, of: shown, loader: loader),
                Self("CSV", .csv, of: shown, loader: loader),
            ]
        case .slides: [Self("PowerPoint", .powerpoint, of: shown, loader: loader)]
        case .page: [Self(MadePageWords.webPage, .webPage, of: shown, loader: loader)]
        default: []
        }
    }

    private static func read(_ kind: ArtifactFile, of shown: ShownArtifact, loader: ReadLoader)
        async -> FileToSave?
    {
        var data = Data()
        var offset: Int?
        while true {
            let params = ArtifactFileParams(
                artifact: shown.artifact.id, version: shown.version, as: kind, offset: offset)
            guard
                case .answered(let piece) = await loader.readOnce(Calls.artifactFile, params),
                let more = Data(base64Encoded: piece.base64)
            else { return nil }
            data += more
            guard let next = piece.nextOffset else {
                return data.count == piece.size ? FileToSave(name: piece.name, data: data) : nil
            }
            // Each piece must start where the last one ended, so a broken
            // service that never ends is not followed.
            guard next == data.count, !more.isEmpty, next < piece.size else { return nil }
            offset = next
        }
    }
}
