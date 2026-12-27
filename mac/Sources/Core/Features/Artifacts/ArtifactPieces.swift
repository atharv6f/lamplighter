// A long artifact comes over the link in pieces. This reads those after the
// first and joins them.

import Foundation
import LinkRecords

extension ShownArtifact {
    /// The whole artifact, or nil when a piece couldn't be read. The later
    /// pieces are asked for at the first one's version, since the artifact may
    /// be changed meanwhile.
    @MainActor init?(startingWith first: ArtifactGetReturns, client: LinkClient) async {
        var text = first.parts
        var offset = 0
        var next = first.nextOffset
        while let start = next {
            // A service that sends the same piece for ever is not followed.
            guard start > offset else { return nil }
            offset = start
            let params = ArtifactGetParams(
                artifact: first.artifact.id, version: first.version, offset: start)
            let answer = await client.read(Calls.artifactGet, params) { _ in }
            guard case .answered(let piece) = answer else { return nil }
            text += piece.parts
            next = piece.nextOffset
        }
        guard let parts = try? JSONDecoder().decode([ArtifactPart].self, from: Data(text.utf8))
        else { return nil }
        self.init(
            artifact: first.artifact, version: first.version, look: first.look, parts: parts)
    }
}
