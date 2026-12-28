// A collection's two marks: the one the service told, and the one of the
// rows a read holds. A read of a collection goes again when the two differ.

import LinkRecords

/// The answer of a collection's read, with the mark of the rows it gave.
public protocol MarkedAnswer: Sendable {
    /// The collection's mark when the rows were read.
    var rev: Rev { get }
}

extension AttentionListReturns: MarkedAnswer {}
extension JobListReturns: MarkedAnswer {}
extension JobRunsReturns: MarkedAnswer {}
extension MemoryListReturns: MarkedAnswer {}
extension SkillListReturns: MarkedAnswer {}
extension ImprovementGetReturns: MarkedAnswer {}
extension ConnectorListReturns: MarkedAnswer {}
extension PageLayoutWantedReturns: MarkedAnswer {}
extension SiteListReturns: MarkedAnswer {}
extension CopyListReturns: MarkedAnswer {}
extension ModelListReturns: MarkedAnswer {}
extension ModelDownloadsReturns: MarkedAnswer {}
extension DiskFolderListReturns: MarkedAnswer {}
extension ModelTestsReturns: MarkedAnswer {}
extension SettingsGetReturns: MarkedAnswer {}
extension SecretListReturns: MarkedAnswer {}
extension PhoneGetReturns: MarkedAnswer {}
extension ArtifactGetReturns: MarkedAnswer {}
extension ArtifactAllReturns: MarkedAnswer {}
extension ArtifactCommentsReturns: MarkedAnswer {}
extension FolderListReturns: MarkedAnswer {}
extension DeletedListReturns: MarkedAnswer {}
extension OperationListReturns: MarkedAnswer {}

extension ReadEntry {
    /// The mark the service told for this read's collection, or nil for a
    /// read of no collection or one no mark was told for yet. A read that
    /// gives no mark of its own is held under this mark, taken when it was
    /// sent.
    func toldMark(in store: Store) -> Rev? {
        collection.flatMap { store.toldMarks[$0] }
    }

    /// Whether the rows held are older than the mark told. With no mark told
    /// there is nothing to compare, and nothing makes the read go again.
    func markIsBehind(in store: Store) -> Bool {
        guard let told = toldMark(in: store) else { return false }
        return heldMark != told
    }

    /// Whether a screen that opens needs no read: the collection's rows are
    /// held at the mark told. With no mark told, each screen reads when it
    /// opens, since nothing would say that the rows changed.
    func holdsToldMark(of store: Store) -> Bool {
        guard case .loaded = state, let told = toldMark(in: store) else { return false }
        return heldMark == told
    }
}
