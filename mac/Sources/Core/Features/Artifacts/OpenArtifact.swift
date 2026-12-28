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

    /// The read of its first piece, which its screen holds.
    public let read: ArtifactGetParams
    /// The artifact, once every piece is in.
    private var whole: ShownArtifact?
    private var couldNotJoin = false
    /// Why it couldn't be read, in the service's own words, when it said so.
    public private(set) var why: MarkedText?
    /// Whether it was gone when last asked about. Only an answer that has it
    /// again changes that, so a deleted page doesn't come back on the screen
    /// while a later read is on its way, or when that one fails.
    private var isGone = false

    @ObservationIgnored private let loader: ReadLoader

    /// The artifact on a source, at a version or as it is now.
    public init(_ artifact: ArtifactId, version: Int? = nil, loader: ReadLoader) {
        read = ArtifactGetParams(artifact: artifact, version: version)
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
        return error.reason == ArtifactPieces.goneReason
    }

    /// Takes in what came of the read of the first piece: shows the artifact
    /// once the pieces after it are read too, or drops one that is gone.
    public func follow() async {
        if saysGone { return drop() }
        guard case .loaded(let first) = loader.state(Calls.artifactGet, read) else { return }
        isGone = false
        // A version never changes, so one that is shown is not read again.
        guard first.version != whole?.version else { return }
        couldNotJoin = false
        why = nil
        let pieces = await ArtifactPieces.all(startingWith: first, loader: loader)
        if case .joined(let shown) = pieces,
            shown.parts.contains(where: { $0.kind == "diagram" })
        {
            await DocumentDiagram.draw(in: shown)
        }
        // The screen went, or asks anew for a later answer.
        guard !Task.isCancelled else { return }
        switch pieces {
        case .joined(let shown): whole = shown
        case .gone: drop()
        case .failed(let said):
            couldNotJoin = true
            why = said
        }
    }

    private func drop() {
        isGone = true
        whole = nil
    }

    /// Reads it again: the owner pressed "Try again", or a change was saved
    /// from here. Once this is back, `state` has what was read.
    public func tryAgain() async {
        await loader.tryAgain(Calls.artifactGet, read)
        await follow()
    }
}
