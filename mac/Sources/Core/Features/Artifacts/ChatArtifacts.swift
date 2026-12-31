// The artifacts made in one chat, as the list at the chat's head shows them.

import LinkRecords
import Words

/// One artifact in the list at a chat's head.
public struct ChatArtifact: Sendable, Equatable, Identifiable {
    /// The artifact.
    public let id: ArtifactId
    /// Its title.
    public let title: RecordText
    /// What it is.
    public let type: ArtifactType
    /// Whether some of its words came from outside.
    public let isOutside: Bool
    /// Its page, beside the chat.
    public let page: Route
}

/// The artifacts made in a chat, the newest change first, as the service gives
/// them. None while it hasn't said.
public func chatArtifacts(_ read: ReadState<ArtifactOfChatReturns>) -> [ChatArtifact] {
    guard case .loaded(let found) = read else { return [] }
    return found.artifacts.map { made in
        ChatArtifact(
            id: made.artifact.id, title: RecordText(made.artifact.title),
            type: made.artifact.type, isOutside: made.artifact.outside,
            page: .artifact(made.session, made.artifact.id))
    }
}
