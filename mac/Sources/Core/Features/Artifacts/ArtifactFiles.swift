// The files an artifact can be saved as: those the service makes, read in
// pieces, and those the app makes itself from the page.

import Foundation
import LinkRecords
import Words

/// A file made from an artifact, or a folder of them, for the owner to put
/// somewhere.
public struct FileToSave: Sendable, Equatable {
    /// What it holds.
    public enum Holds: Sendable, Equatable {
        /// The bytes of a file.
        case data(Data)
        /// The files of a folder.
        case files([FileToSave])
    }

    /// Its name, with its ending. A folder has none.
    public let name: String
    /// What is in it.
    public let holds: Holds

    /// A file.
    public init(name: String, data: Data) {
        self.name = name
        holds = .data(data)
    }

    /// A folder.
    init(folder name: String, of files: [FileToSave]) {
        self.name = name
        holds = .files(files)
    }

    /// The same under another name, with the ending it has.
    func named(_ name: String) -> FileToSave {
        guard case .data(let data) = holds else { return self }
        let ending = (self.name as NSString).pathExtension
        return FileToSave(name: "\(Self.plain(name)).\(ending)", data: data)
    }

    /// The save panel takes a slash for a colon and shows it as one.
    static func plain(_ name: String) -> String {
        name.replacing("/", with: " ").replacing(":", with: " ")
    }
}

/// One kind of file an artifact can be saved as.
public struct ArtifactFileKind {
    /// What the menu calls it.
    public let title: AppWords
    /// What the owner should know before they save it. Nil for nothing.
    public let note: AppWords?
    /// Makes it. It gives nil when it couldn't be made.
    public let make: @MainActor () async -> FileToSave?

    init(_ title: AppWords, make: @escaping @MainActor () async -> FileToSave?) {
        self.title = title
        note = nil
        self.make = make
    }

    /// A file the app makes itself, such as a picture of the page, named
    /// after the artifact, and the tab when it is of one.
    public init(
        _ title: AppWords, of shown: ShownArtifact, ending: String,
        make: @escaping @MainActor () async -> Data?
    ) {
        let name =
            shown.namedTab.map { "\(shown.artifact.title) - \($0.name)" } ?? shown.artifact.title
        self.init(title) {
            guard let data = await make() else { return nil }
            return FileToSave(name: "\(FileToSave.plain(name)).\(ending)", data: data)
        }
    }

    /// A file the service makes from the version shown: from its tab, or from
    /// every tab that such a file can hold.
    init(
        _ file: ServiceFile, of shown: ShownArtifact, tab: PartId?, loader: ReadLoader
    ) {
        title = file.title
        note = file.kind == .webPage ? MadePageWords.leavesTheWalls : nil
        make = { await Self.read(file.kind, of: shown, tab: tab, loader: loader) }
    }

    /// The files the service makes from what is shown.
    public static func fromService(_ shown: ShownArtifact, loader: ReadLoader) -> [Self] {
        ServiceFile.of(shown.type).map {
            Self($0, of: shown, tab: shown.namedTab?.id, loader: loader)
        }
    }

    fileprivate static func read(
        _ kind: ArtifactFile, of shown: ShownArtifact, tab: PartId?, loader: ReadLoader
    ) async -> FileToSave? {
        var data = Data()
        var offset: Int?
        while true {
            let params = ArtifactFileParams(
                artifact: shown.artifact.id, version: shown.version, tab: tab, as: kind,
                offset: offset)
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

/// A kind of file the service makes.
struct ServiceFile {
    let title: AppWords
    let kind: ArtifactFile

    /// Those it makes from an artifact, or a tab, of this type.
    static func of(_ type: ArtifactType) -> [Self] {
        switch type {
        case .document: [Self(title: "Word", kind: .word)]
        case .sheet: [Self(title: "Excel", kind: .excel), Self(title: "CSV", kind: .csv)]
        case .slides: [Self(title: "PowerPoint", kind: .powerpoint)]
        case .page: [Self(title: MadePageWords.webPage, kind: .webPage)]
        default: []
        }
    }
}
