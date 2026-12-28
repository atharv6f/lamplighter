// A long artifact comes over the link in pieces. This reads those after the
// first and joins them.

import Foundation
import LinkRecords

/// What came of reading something that comes in pieces.
enum Pieces<Whole> {
    case joined(Whole)
    /// The artifact was deleted meanwhile.
    case gone
    /// It couldn't be read. The service's own words say why, when its sums
    /// couldn't be worked out.
    case failed(MarkedText?)

    func map<Other>(_ change: (Whole) -> Other) -> Pieces<Other> {
        switch self {
        case .joined(let whole): .joined(change(whole))
        case .gone: .gone
        case .failed(let why): .failed(why)
        }
    }
}

/// Reads an artifact's later pieces.
enum ArtifactPieces {
    /// The most pieces of one artifact the app reads: far more than any page
    /// it could draw. A broken service that never ends is not followed.
    static let most = 100

    /// What the service says of an artifact that is not there.
    static let goneReason = "no_such"
    /// What it says of a sheet that takes too long, or whose program failed.
    static let notWorkedOutReason = "not_worked_out"

    /// Reads all that is shown at the first piece's version, since the
    /// artifact may be changed meanwhile. A sheet shows its tables with their
    /// numbers worked out, so its parts are not read as well.
    @MainActor static func all(startingWith first: ArtifactGetReturns, loader: ReadLoader) async
        -> Pieces<ShownArtifact>
    {
        func shown(_ parts: [ArtifactPart], _ tables: [ShownTable]) -> ShownArtifact {
            ShownArtifact(
                artifact: first.artifact, version: first.version, look: first.look, parts: parts,
                tables: tables)
        }
        let artifact = first.artifact.id
        if first.artifact.type == .sheet {
            let tables: Pieces<[ShownTable]> = await join("", next: 0) { start in
                let params = SheetValuesParams(
                    artifact: artifact, version: first.version, offset: start)
                return await loader.readOnce(Calls.sheetValues, params)
                    .map { ($0.tables, $0.nextOffset) }
            }
            return tables.map { shown([], $0) }
        }
        let parts: Pieces<[ArtifactPart]> = await join(first.parts, next: first.nextOffset) {
            start in
            let params = ArtifactGetParams(
                artifact: artifact, version: first.version, offset: start)
            return await loader.readOnce(Calls.artifactGet, params)
                .map { ($0.parts, $0.nextOffset) }
        }
        return parts.map { shown($0, []) }
    }

    /// Reads the pieces of a long text from `next` on, joins them to what
    /// came before, and reads the whole as JSON.
    @MainActor private static func join<Whole: Decodable>(
        _ before: String, next: Int?,
        reading piece: @MainActor (Int) async -> CallAnswer<(String, Int?)>
    ) async -> Pieces<Whole> {
        var text = before
        var next = next
        var pieces = 1
        while let start = next {
            guard pieces < most else { return .failed(nil) }
            switch await piece(start) {
            case .answered(let (more, after)):
                text += more
                next = after
                pieces += 1
            case .refused(let error) where error.reason == goneReason: return .gone
            case .refused(let error) where error.reason == notWorkedOutReason:
                return .failed(error.message)
            default: return .failed(nil)
            }
        }
        return (try? JSONDecoder().decode(Whole.self, from: Data(text.utf8))).map(Pieces.joined)
            ?? .failed(nil)
    }
}
