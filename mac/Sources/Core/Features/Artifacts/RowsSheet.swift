// The sheet a page keeps its rows in, when it gives none: why that is so, and
// bringing it back when the owner deleted it.

import LinkRecords
import Observation

/// The sheet a page names for its rows, while the page is open.
@MainActor @Observable public final class RowsSheet {
    /// Why a page gets no rows, though nothing in the page is wrong.
    public enum Trouble: Sendable, Equatable {
        /// The sheet isn't there.
        case gone
        /// Its formulas couldn't be worked out. The service's words say why.
        case notWorkedOut(MarkedText)
        /// The service gave no answer the app can use.
        case notRead
    }

    /// Why the last ask for the page's rows brought none. Nil when it did.
    public private(set) var trouble: Trouble?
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
        guard trouble != nil else { return }
        trouble = nil
        deleted = nil
        bringingBack = nil
    }

    /// The service refused its rows, or gave no answer.
    func wasRefused(_ error: ErrorData?) {
        guard id != nil else { return }
        trouble =
            switch error?.reason {
            case ArtifactPieces.goneReason: .gone
            case ArtifactPieces.notWorkedOutReason: (error?.message).map(Trouble.notWorkedOut)
            default: .notRead
            }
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
