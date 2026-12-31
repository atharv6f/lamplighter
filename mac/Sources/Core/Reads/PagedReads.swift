// The reads that give a list a page at a time, each with the way to ask for
// one page.

import LinkRecords

extension NoticeListParams: PagedParams {
    /// One page of notices.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(cursor: cursor, limit: limit)
    }
}

extension SessionListParams: PagedParams {
    /// One page of sessions, of the same kinds and folder.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(kinds: kinds, folder: folder, cursor: cursor, limit: limit)
    }
}

extension QuestionHistoryParams: PagedParams {
    /// One page of answered questions, of the same job.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(job: job, cursor: cursor, limit: limit)
    }
}

extension JobRunsParams: PagedParams {
    /// One page of runs, with the same filter.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(job: job, states: states, from: from, to: to, cursor: cursor, limit: limit)
    }
}

extension MemoryListParams: PagedParams {
    /// One page of memories, of the same statuses.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(statuses: statuses, cursor: cursor, limit: limit)
    }
}

extension ExperimentListParams: PagedParams {
    /// One page of experiments.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(cursor: cursor, limit: limit)
    }
}

extension PrivacyLeftParams: PagedParams {
    /// One page of what left this Mac, in the same days and kinds.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(from: from, to: to, kinds: kinds, cursor: cursor, limit: limit)
    }
}

extension RecordDecisionsParams: PagedParams {
    /// One page of decisions, with the same filter.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(from: from, to: to, rule: rule, cursor: cursor, limit: limit)
    }
}

extension ArtifactAllParams: PagedParams {
    /// One page of what was made, of the same type and with the same words.
    public func page(_ cursor: Cursor?, limit: Int) -> Self {
        Self(type: type, words: words, cursor: cursor, limit: limit)
    }
}

extension SentListParams: PagedParams {
    /// The same params for one page.
    public func page(_ cursor: Cursor?, limit: Int) -> SentListParams {
        SentListParams(cursor: cursor, limit: limit)
    }
}

extension NoticeListReturns: PagedReturns {}
extension SessionListReturns: PagedReturns {}
extension QuestionHistoryReturns: PagedReturns {}
extension JobRunsReturns: PagedReturns {}
extension MemoryListReturns: PagedReturns {}
extension ExperimentListReturns: PagedReturns {}
extension PrivacyLeftReturns: PagedReturns {}
extension RecordDecisionsReturns: PagedReturns {}
extension ArtifactAllReturns: PagedReturns {}
extension SentListReturns: PagedReturns {}
