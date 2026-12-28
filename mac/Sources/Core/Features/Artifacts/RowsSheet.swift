// The sheet a page keeps its rows in, once it isn't there: whether that is so,
// and bringing it back when the owner deleted it.

import LinkRecords
import Observation

/// The sheet a page names for its rows, while the page is open.
@MainActor @Observable public final class RowsSheet {
    /// Whether the page's rows were asked for and their sheet wasn't there.
    public private(set) var isGone = false
    /// The act that brings it back, once it was pressed.
    public private(set) var bringingBack: BringBackControl?
    /// The sheet among what the owner deleted. Nil when it isn't there either.
    private var deleted: DeletedThing?

    /// Nil for a page that names no sheet. Such a page is at fault itself when
    /// it asks for rows.
    @ObservationIgnored private let id: ArtifactId?
    @ObservationIgnored private let loader: ReadLoader
    @ObservationIgnored private let acts: ActRunner?

    init(_ id: ArtifactId?, loader: ReadLoader, acts: ActRunner?) {
        self.id = id
        self.loader = loader
        self.acts = acts
    }

    /// Whether the owner can bring it back from here.
    public var canComeBack: Bool { deleted != nil && acts != nil }

    /// The service gave its rows.
    func wasRead() {
        guard isGone else { return }
        isGone = false
        deleted = nil
        bringingBack = nil
    }

    /// The service refused its rows.
    func wasRefused(_ error: ErrorData) {
        guard id != nil, error.reason == ArtifactPieces.goneReason else { return }
        isGone = true
    }

    /// Looks for it among what the owner deleted.
    public func look() async {
        guard case .answered(let list) = await loader.readOnce(Calls.deletedList, .init())
        else { return }
        deleted = list.things.first { $0.thingKind == .artifact && $0.id == id?.rawValue }
    }

    /// The owner pressed "Bring back".
    public func bringBack() async {
        guard let deleted, let control = bringingBack ?? acts?.control(for: Calls.deletedBringBack)
        else { return }
        bringingBack = control
        await control.press(
            DeletedBringBackParams(thingKind: deleted.thingKind, id: deleted.id))
    }
}

extension ShownArtifact {
    /// The sheet a page names for its rows.
    public var rowsSheet: ArtifactId? {
        parts.lazy.compactMap { part in
            part.kind == "page" ? part.settings["rows_in"]?.string : nil
        }.first.map(ArtifactId.init(rawValue:))
    }
}
