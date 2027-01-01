// The pages the service waits for the app to lay out: read when their list
// changes, laid out one at a time, and answered.

import Foundation
import LinkRecords
import Observation

/// Lays pages out for the main service, for the app's whole run.
@MainActor public final class PageLayoutDesk {
    private let loader: ReadLoader
    private let acts: ActRunner
    private let measure: @MainActor (ShownArtifact) async -> String?
    /// The waits that got their answer. The list still holds them until the
    /// service says that it changed.
    private var answered: Set<PageLayoutId> = []

    /// Makes the desk. `measure` draws an artifact off the screen and gives
    /// what it measured as JSON, or nil when it can't.
    public init(
        loader: ReadLoader, acts: ActRunner,
        measure: @escaping @MainActor (ShownArtifact) async -> String?
    ) {
        self.loader = loader
        self.acts = acts
        self.measure = measure
    }

    /// Answers each wait as it comes, until the task is cancelled.
    public func run() async {
        let read = PageLayoutWantedParams()
        let held = Task { await loader.holdUntilCancelled(Calls.pageLayoutWanted, read) }
        defer { held.cancel() }
        while !Task.isCancelled {
            let changed = OnceSignal()
            let wanted = withObservationTracking {
                loader.state(Calls.pageLayoutWanted, read).answer?.wanted ?? []
            } onChange: {
                Task { @MainActor in changed.fire() }
            }
            answered.formIntersection(wanted.map(\.id))
            if let next = wanted.first(where: { !answered.contains($0.id) }) {
                answered.insert(next.id)
                await answer(next)
            } else {
                await changed.wait()
            }
        }
    }

    private func answer(_ wanted: PageLayoutWanted) async {
        var found: String?
        if let shown = await artifact(wanted), let measured = await measure(shown),
            Self.fits(measured)
        {
            found = measured
        }
        // A page that can't be laid out is answered too, so nothing waits
        // for it in vain.
        await acts.control(for: Calls.pageLayoutAnswer).press(
            PageLayoutAnswerParams(layout: wanted.id, found: found))
    }

    /// The most bytes an answer takes in its line. The service ends the
    /// connection at a line of more than a mebibyte, and an act that got no
    /// answer is sent again.
    static let longest = 1_000_000

    /// Whether the service can take an answer.
    public static func fits(_ measured: String) -> Bool {
        ((try? JSONEncoder().encode(measured))?.count ?? .max) <= longest
    }

    private func artifact(_ wanted: PageLayoutWanted) async -> ShownArtifact? {
        let params = ArtifactGetParams(
            artifact: wanted.artifact, version: wanted.version, tab: wanted.tab)
        let answer = await loader.client.read(Calls.artifactGet, params) { _ in }
        guard case .answered(let first) = answer,
            case .joined(let shown) = await ArtifactPieces.all(startingWith: first, loader: loader)
        else { return nil }
        return shown
    }
}
