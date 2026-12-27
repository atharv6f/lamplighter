// A long artifact comes over the link in pieces. This reads those after the
// first and joins them.

import Foundation
import LinkRecords

/// What came of reading an artifact's later pieces.
enum ArtifactPieces {
    case joined(ShownArtifact)
    /// The artifact was deleted meanwhile.
    case gone
    case failed

    /// The most pieces of one artifact the app reads: far more than any page
    /// it could draw. A broken service that never ends is not followed.
    static let most = 100

    /// What the service says of an artifact that is not there.
    static let goneReason = "no_such"

    /// Reads the later pieces at the first one's version, since the artifact
    /// may be changed meanwhile, and joins them.
    @MainActor init(startingWith first: ArtifactGetReturns, client: LinkClient) async {
        var text = first.parts
        var next = first.nextOffset
        var pieces = 1
        while let start = next, !Task.isCancelled {
            guard pieces < Self.most else {
                self = .failed
                return
            }
            let params = ArtifactGetParams(
                artifact: first.artifact.id, version: first.version, offset: start)
            switch await client.read(Calls.artifactGet, params, apply: { _ in }) {
            case .answered(let piece):
                text += piece.parts
                next = piece.nextOffset
                pieces += 1
            case .refused(let error) where error.reason == Self.goneReason:
                self = .gone
                return
            default:
                self = .failed
                return
            }
        }
        guard let parts = try? JSONDecoder().decode([ArtifactPart].self, from: Data(text.utf8))
        else {
            self = .failed
            return
        }
        self = .joined(
            ShownArtifact(
                artifact: first.artifact, version: first.version, look: first.look, parts: parts))
    }
}
