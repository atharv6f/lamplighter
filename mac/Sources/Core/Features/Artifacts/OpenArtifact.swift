// One artifact while it is open in the app. The loader holds the first piece
// of it, as it holds every screen's read. The pieces after the first, which
// only a long artifact has, are read here and joined to it.

import Foundation
import LinkRecords
import Observation

/// One artifact, while it is open.
@MainActor @Observable public final class OpenArtifact {
    /// What its place shows.
    public enum State: Sendable, Equatable {
        /// It is being read.
        case reading
        /// It couldn't be read.
        case couldNotRead
        /// It was deleted, or was never there.
        case gone
        /// The artifact.
        case shown(ShownArtifact)
    }

    /// What came of the read of the first piece. The screen calls `follow`
    /// each time it moves.
    public struct Moment: Sendable, Equatable {
        let answer: Int
        let saysGone: Bool
    }

    /// The most pieces of one artifact the app reads: far more than any page
    /// it could draw. A broken service that never ends is not followed.
    static let mostPieces = 100

    /// The read of its first piece, which its screen holds.
    public let read: ArtifactGetParams
    /// The artifact, once every piece is in.
    private var whole: ShownArtifact?
    private var couldNotJoin = false
    /// Whether it was gone when last asked about. Only an answer that has it
    /// again changes that, so a deleted page doesn't come back on the screen
    /// while a later read is on its way, or when that one fails.
    private var isGone = false

    @ObservationIgnored private let loader: ReadLoader

    /// The newest version of the artifact, on a source.
    public init(_ artifact: ArtifactId, loader: ReadLoader) {
        read = ArtifactGetParams(artifact: artifact)
        self.loader = loader
    }

    /// What its place shows. An artifact that is shown stays there when a
    /// later read of it fails, so what was typed into its page is not lost
    /// over a short break in the connection.
    public var state: State {
        if isGone || saysGone { return .gone }
        if let whole { return .shown(whole) }
        if case .failed = loader.state(Calls.artifactGet, read) { return .couldNotRead }
        return couldNotJoin ? .couldNotRead : .reading
    }

    /// Where the read of the first piece is now.
    public var moment: Moment {
        Moment(answer: loader.answerNumber(Calls.artifactGet, read), saysGone: saysGone)
    }

    private var saysGone: Bool {
        guard case .failed(.refused(let error)) = loader.state(Calls.artifactGet, read)
        else { return false }
        return error.reason == Self.gone
    }

    private static let gone = "no_such"

    /// Takes in what came of the read of the first piece: shows the artifact
    /// once the pieces after it are read too, or drops one that is gone.
    public func follow() async {
        if saysGone { return drop() }
        guard case .loaded(let first) = loader.state(Calls.artifactGet, read) else { return }
        isGone = false
        // A version never changes, so one that is shown is not read again.
        guard first.version != whole?.version else { return }
        couldNotJoin = false
        let joined = await join(startingWith: first)
        // The screen went, or asks anew for a later answer.
        guard !Task.isCancelled else { return }
        switch joined {
        case .parts(let parts):
            whole = ShownArtifact(
                artifact: first.artifact, version: first.version, look: first.look, parts: parts)
        case .gone: drop()
        case .failed: couldNotJoin = true
        }
    }

    private func drop() {
        isGone = true
        whole = nil
    }

    /// The owner pressed "Try again".
    public func tryAgain() async {
        await loader.tryAgain(Calls.artifactGet, read)
    }

    private enum Joined {
        case parts([ArtifactPart])
        case gone
        case failed
    }

    /// Reads the later pieces at the first one's version, since the artifact
    /// may be changed meanwhile, and joins them.
    private func join(startingWith first: ArtifactGetReturns) async -> Joined {
        var text = first.parts
        var next = first.nextOffset
        var pieces = 1
        while let start = next, !Task.isCancelled {
            guard pieces < Self.mostPieces else { return .failed }
            let params = ArtifactGetParams(
                artifact: read.artifact, version: first.version, offset: start)
            switch await loader.client.read(Calls.artifactGet, params, apply: { _ in }) {
            case .answered(let piece):
                text += piece.parts
                next = piece.nextOffset
                pieces += 1
            case .refused(let error) where error.reason == Self.gone: return .gone
            default: return .failed
            }
        }
        let parts = try? JSONDecoder().decode([ArtifactPart].self, from: Data(text.utf8))
        return parts.map(Joined.parts) ?? .failed
    }
}
