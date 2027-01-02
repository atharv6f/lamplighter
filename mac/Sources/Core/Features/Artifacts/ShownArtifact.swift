// An artifact as the app shows it: what the link's read gives, with its
// parts read from their JSON text.

import Foundation
import LinkRecords

/// One part of an artifact: a heading, a row of a sheet, a whole page. What
/// its settings and its body hold is up to its kind and the artifact's type.
public struct ArtifactPart: Decodable, Sendable, Equatable {
    /// Its id, `p-` and twelve hex digits.
    public let id: String
    /// What it is, such as `heading`.
    public let kind: String
    /// The part it is under. Nil at the top.
    public let parent: String?
    /// Its name, which may be empty.
    public let name: String
    /// How it is laid out.
    public let settings: [String: Json]
    /// What it holds.
    public let body: [String: Json]
}

/// An artifact at one version, or one of its tabs. A tab is shown as an
/// artifact without tabs is, so most of the app doesn't tell them apart.
public struct ShownArtifact: Sendable, Equatable {
    /// What it is now.
    public let artifact: Artifact
    /// The version shown.
    public let version: Int
    /// Its look at that version.
    public let look: ArtifactLook
    /// Its parts in reading order, each before the parts under it. Empty for
    /// a sheet, which is shown by its tables.
    public let parts: [ArtifactPart]
    /// A sheet's tables with their numbers worked out. Empty for other types.
    public let tables: [ShownTable]
    /// All its tabs, in their order. Empty when it has none.
    public let tabs: [ArtifactTab]
    /// The tab these are the parts of. Nil when it has none.
    public let tab: PartId?

    /// What is shown: the tab's type, or that of an artifact without tabs.
    public var type: ArtifactType { tabs.type(of: tab) ?? artifact.type }

    /// The tab, when there are others. The name of an only one is seen nowhere.
    public var namedTab: ArtifactTab? {
        tabs.count > 1 ? tabs.first { $0.id == tab } : nil
    }

    /// Makes the value.
    public init(
        artifact: Artifact, version: Int, look: ArtifactLook, parts: [ArtifactPart],
        tables: [ShownTable] = [], tabs: [ArtifactTab] = [], tab: PartId? = nil
    ) {
        self.tabs = tabs
        self.tab = tab
        self.artifact = artifact
        self.version = version
        self.look = look
        self.parts = parts
        self.tables = tables
    }
}

extension ShownArtifact {
    /// The tab a button in a page asks for, when it is one of these. What a
    /// page says may be a model's words.
    func tab(askedBy text: String) -> PartId? {
        struct Asked: Decodable { let tab: String }
        let asked = try? JSONDecoder().decode(Asked.self, from: Data(text.utf8))
        return tabs.first { $0.id.rawValue == asked?.tab }?.id
    }
}

extension ArtifactGetReturns {
    /// What is given: the tab's type, or that of an artifact without tabs.
    var typeShown: ArtifactType { tabs.type(of: tab) ?? artifact.type }
}

extension [ArtifactTab] {
    fileprivate func type(of tab: PartId?) -> ArtifactType? { first { $0.id == tab }?.type }
}
