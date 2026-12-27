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

/// An artifact at one version.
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

    /// Makes the value.
    public init(
        artifact: Artifact, version: Int, look: ArtifactLook, parts: [ArtifactPart],
        tables: [ShownTable] = []
    ) {
        self.artifact = artifact
        self.version = version
        self.look = look
        self.parts = parts
        self.tables = tables
    }
}
