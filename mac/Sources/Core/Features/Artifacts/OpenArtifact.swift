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

    /// The read of its first piece, which its screen holds.
    public let read: ArtifactGetParams
    /// The artifact, once every piece is in.
    private var whole: ShownArtifact?
    private var couldNotJoin = false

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
        let now = loader.state(Calls.artifactGet, read)
        if case .failed(.refused(let error)) = now, error.reason == "no_such" { return .gone }
        if let whole { return .shown(whole) }
        if case .failed = now { return .couldNotRead }
        return couldNotJoin ? .couldNotRead : .reading
    }

    /// The first piece as it was read last. Each time it changes, the screen
    /// asks for the rest.
    public var firstPiece: ArtifactGetReturns? {
        guard case .loaded(let answer) = loader.state(Calls.artifactGet, read) else { return nil }
        return answer
    }

    /// Reads the pieces after the first, and shows the artifact.
    public func readTheRest() async {
        // A version never changes, so one that is shown is not read again.
        guard let first = firstPiece, first.version != whole?.version else { return }
        couldNotJoin = false
        let parts = await parts(startingWith: first)
        let tables = first.artifact.type == .sheet ? await tables(at: first.version) : []
        // A newer version came in meanwhile, and is being read.
        guard !Task.isCancelled, firstPiece?.version == first.version else { return }
        guard let parts, let tables else {
            couldNotJoin = true
            return
        }
        whole = ShownArtifact(
            artifact: first.artifact, version: first.version, look: first.look, parts: parts,
            tables: tables)
    }

    /// The owner pressed "Try again".
    public func tryAgain() async {
        await loader.tryAgain(Calls.artifactGet, read)
        await readTheRest()
    }

    /// Every part, or nil when a piece couldn't be read. The later pieces are
    /// asked for at the first one's version, since the artifact may be
    /// changed meanwhile.
    private func parts(startingWith first: ArtifactGetReturns) async -> [ArtifactPart]? {
        var text = first.parts
        var offset = 0
        var next = first.nextOffset
        while let start = next {
            // A service that sends the same piece for ever is not followed.
            guard start > offset else { return nil }
            offset = start
            let params = ArtifactGetParams(
                artifact: read.artifact, version: first.version, offset: start)
            let answer = await loader.client.read(Calls.artifactGet, params) { _ in }
            guard case .answered(let piece) = answer else { return nil }
            text += piece.parts
            next = piece.nextOffset
        }
        return try? JSONDecoder().decode([ArtifactPart].self, from: Data(text.utf8))
    }

    /// What a sheet shows at a version, or nil when it couldn't be read or
    /// worked out.
    private func tables(at version: Int) async -> [ShownTable]? {
        var text = ""
        var offset: Int?
        repeat {
            let params = SheetValuesParams(
                artifact: read.artifact, version: version, offset: offset)
            let answer = await loader.client.read(Calls.sheetValues, params) { _ in }
            guard case .answered(let piece) = answer else { return nil }
            // A service that sends the same piece for ever is not followed.
            if let next = piece.nextOffset, next <= offset ?? 0 { return nil }
            text += piece.tables
            offset = piece.nextOffset
        } while offset != nil
        return try? JSONDecoder().decode([ShownTable].self, from: Data(text.utf8))
    }
}
