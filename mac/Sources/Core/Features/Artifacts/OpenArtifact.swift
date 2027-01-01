// One artifact, or one tab of it, while it is open in the app. The loader holds the first piece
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

    /// The read of its first piece, which its screen holds. An artifact with
    /// tabs is asked for the tab that is shown, once that is known: the tab
    /// that comes first may be another one by the next read.
    public private(set) var read: ArtifactGetParams
    /// The artifact, once every piece is in.
    private var whole: ShownArtifact?
    private var couldNotJoin = false
    /// Whether the service works out the sums of a sheet now, which may take
    /// it some seconds.
    public private(set) var isWorkingOut = false
    /// Counts how often another tab came in place of the one shown, since that
    /// one was deleted. Each time its page is another one.
    public private(set) var otherTabs = 0
    /// Whether it was gone when last asked about. Only an answer that has it
    /// again changes that, so a deleted page doesn't come back on the screen
    /// while a later read is on its way, or when that one fails.
    private var isGone = false

    @ObservationIgnored private let loader: ReadLoader
    /// The read of the later pieces that began last, and the version it is of.
    @ObservationIgnored private var joining:
        (version: Int, pieces: Task<Pieces<ShownArtifact>, Never>)?

    /// The artifact on a source, at a version or as it is now. With no `tab`
    /// it is the first one, when there are any.
    public init(
        _ artifact: ArtifactId, version: Int? = nil, tab: PartId? = nil, loader: ReadLoader
    ) {
        read = ArtifactGetParams(artifact: artifact, version: version, tab: tab)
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
        let pieces = await joined(startingWith: first)
        if case .joined(let shown) = pieces,
            shown.parts.contains(where: { $0.kind == "diagram" })
        {
            await DocumentDiagram.draw(in: shown)
        }
        // The screen went, or asks anew for a later answer.
        guard !Task.isCancelled else { return }
        switch pieces {
        case .joined(let shown):
            if let tab = whole?.tab, tab != shown.tab { otherTabs += 1 }
            whole = shown
            read = ArtifactGetParams(
                artifact: read.artifact, version: read.version, tab: shown.tab)
        case .gone: drop()
        case .failed: couldNotJoin = true
        }
    }

    /// Reads the later pieces. The screen follows each answer, and so does a
    /// change saved from it: both get the one read, since a large sheet takes
    /// the service seconds each time.
    private func joined(startingWith first: ArtifactGetReturns) async -> Pieces<ShownArtifact> {
        // One that came whole is there at once, with no moment of an empty bar.
        guard first.typeShown == .sheet || first.nextOffset != nil else {
            return await ArtifactPieces.all(startingWith: first, loader: loader)
        }
        if let joining, joining.version == first.version {
            let whole = await joining.pieces.value
            // It ended with the screen that began it, and this one still waits.
            guard joining.pieces.isCancelled, !Task.isCancelled else { return whole }
        }
        let pieces = Task { [loader] in
            await ArtifactPieces.all(startingWith: first, loader: loader)
        }
        joining = (first.version, pieces)
        isWorkingOut = first.typeShown == .sheet
        let whole = await withTaskCancellationHandler {
            await pieces.value
        } onCancel: {
            pieces.cancel()
        }
        // A later version may be read by now.
        if joining?.pieces == pieces {
            joining = nil
            isWorkingOut = false
        }
        return whole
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
